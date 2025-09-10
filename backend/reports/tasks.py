import os
import csv
import logging
import traceback
from datetime import timedelta

from celery import shared_task
from celery.exceptions import MaxRetriesExceededError
from django.utils import timezone
from django.conf import settings

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.units import inch

from ingestion.models import MicrogridData
from metrics.services import calculate_kpis
from .models import GeneratedReport

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=60, queue='reports')
def generate_report_task(self, report_id):
    """
    Asynchronous Celery task to generate a report with retries and status updates.
    """
    try:
        report = GeneratedReport.objects.get(id=report_id)
        report.status = "processing"
        report.save()

        config = report.configuration

        # --- Date range handling ---
        end_date = timezone.now().date()
        if config.date_range == "today":
            start_date = end_date
        elif config.date_range == "yesterday":
            start_date = end_date - timedelta(days=1)
            end_date = start_date
        elif config.date_range == "last_7_days":
            start_date = end_date - timedelta(days=7)
        elif config.date_range == "last_30_days":
            start_date = end_date - timedelta(days=30)
        elif config.date_range == "this_month":
            start_date = end_date.replace(day=1)
        else:  # custom
            start_date = config.start_date
            end_date = config.end_date

        # --- Data & KPIs ---
        # Use the metrics service function directly
        kpis = calculate_kpis(start_date, end_date)
        
        # Get raw data for additional processing if needed
        data = MicrogridData.objects.filter(
            timestamp__date__gte=start_date,
            timestamp__date__lte=end_date,
        )

        # --- Format-specific generation ---
        generated_file_path = None
        if config.format == "pdf":
            generated_file_path = generate_pdf_report(config, kpis, data, start_date, end_date)
        elif config.format == "md":
            generated_file_path = generate_markdown_report(config, kpis, data, start_date, end_date)
        elif config.format == "csv":
            generated_file_path = generate_csv_report(config, kpis, data, start_date, end_date)
        else:
            raise ValueError(f"Unsupported report format: {config.format}")

        if generated_file_path:
            report.file.name = generated_file_path
            report.status = "completed"
            report.completed_at = timezone.now()
            report.save()
            logger.info(f"✅ Successfully generated report {report_id} as {config.format}")
        else:
            raise Exception("Report generation failed to produce a file path.")

    except Exception as exc:
        logger.error(
            f"❌ Error generating report {report_id}: {exc}\n{traceback.format_exc()}"
        )
        try:
            report = GeneratedReport.objects.get(id=report_id)
            report.status = "failed"
            report.error_message = str(exc)
            report.completed_at = timezone.now()
            report.save()
        except Exception:
            pass
        # Retry mechanism
        if self.request.retries < self.max_retries:
            raise self.retry(countdown=60, exc=exc)


# ---------------------------------------------------------------------
# Report Generators
# ---------------------------------------------------------------------

def generate_pdf_report(config, kpis, data, start_date, end_date):
    """Generate PDF report"""
    filename = f"report_{config.id}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    reports_dir = os.path.join(settings.MEDIA_ROOT, "reports")
    os.makedirs(reports_dir, exist_ok=True)
    file_path = os.path.join(reports_dir, filename)

    doc = SimpleDocTemplate(file_path, pagesize=A4)
    styles = getSampleStyleSheet()
    elements = []

    # Title
    title_style = ParagraphStyle(
        "Title", parent=styles["Heading1"], fontSize=18, spaceAfter=30, alignment=1
    )
    elements.append(Paragraph(f"{config.name}", title_style))

    # Date range
    elements.append(Paragraph(f"Période: {start_date} au {end_date}", styles["Normal"]))
    elements.append(Spacer(1, 0.2 * inch))

    # KPI Table
    elements.append(Paragraph("Indicateurs Clés de Performance", styles["Heading2"]))
    kpi_data = [["KPI", "Valeur", "Unité"]]
    
    kpi_labels = {
        'consommation_totale': 'Consommation totale',
        'production_totale': 'Production totale',
        'production_battery': 'Production batterie',
        'production_pv': 'Production PV',
        'production_fc': 'Production FC',
        'autonomie': 'Autonomie',
        'pertes': 'Pertes',
        'pic_consommation': 'Pic de consommation',
        'pic_production': 'Pic de production',
        'ratio_renewables': 'Ratio renouvelables',
        'voltage_moyen': 'Voltage moyen',
        'frequence_moyenne': 'Fréquence moyenne'
    }
    
    for key, value in kpis.items():
        if key in kpi_labels:
            label = kpi_labels[key]
            if key in ["autonomie", "ratio_renewables"]:
                kpi_data.append([label, f"{value:.2f}", "%"])
            elif key in ["consommation_totale", "production_totale", "production_battery", "production_pv", "production_fc", "pertes"]:
                kpi_data.append([label, f"{value:.2f}", "kWh"])
            elif key in ["pic_consommation", "pic_production"]:
                kpi_data.append([label, f"{value:.2f}", "kW"])
            elif key == "voltage_moyen":
                kpi_data.append([label, f"{value:.2f}", "V"])
            elif key == "frequence_moyenne":
                kpi_data.append([label, f"{value:.2f}", "Hz"])

    table = Table(kpi_data)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.grey),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 12),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 12),
                ("BACKGROUND", (0, 1), (-1, -1), colors.beige),
                ("GRID", (0, 0), (-1, -1), 1, colors.black),
            ]
        )
    )
    elements.append(table)
    elements.append(Spacer(1, 0.5 * inch))

    # Additional info
    elements.append(Paragraph("Informations complémentaires", styles["Heading2"]))
    elements.append(Paragraph(f"Type de rapport: {config.get_report_type_display()}", styles["Normal"]))
    elements.append(Paragraph(f"Généré le: {timezone.now().strftime('%d/%m/%Y à %H:%M')}", styles["Normal"]))
    elements.append(Paragraph(f"Nombre de points de données: {data.count()}", styles["Normal"]))

    doc.build(elements)
    return f"reports/{filename}"


def generate_markdown_report(config, kpis, data, start_date, end_date):
    """Generate Markdown report"""
    filename = f"report_{config.id}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.md"
    reports_dir = os.path.join(settings.MEDIA_ROOT, "reports")
    os.makedirs(reports_dir, exist_ok=True)
    file_path = os.path.join(reports_dir, filename)

    with open(file_path, "w", encoding="utf-8") as f:
        f.write(f"# {config.name}\n\n")
        f.write(f"**Période:** {start_date} au {end_date}\n\n")
        f.write(f"**Type:** {config.get_report_type_display()}\n\n")
        f.write(f"**Généré le:** {timezone.now().strftime('%d/%m/%Y à %H:%M')}\n\n")
        
        if config.description:
            f.write(f"**Description:** {config.description}\n\n")

        f.write("## Indicateurs Clés de Performance\n\n")
        f.write("| KPI | Valeur | Unité |\n|-----|--------|-------|\n")
        
        kpi_labels = {
            'consommation_totale': 'Consommation totale',
            'production_totale': 'Production totale',
            'production_battery': 'Production batterie',
            'production_pv': 'Production PV',
            'production_fc': 'Production FC',
            'autonomie': 'Autonomie',
            'pertes': 'Pertes',
            'pic_consommation': 'Pic de consommation',
            'pic_production': 'Pic de production',
            'ratio_renewables': 'Ratio renouvelables',
            'voltage_moyen': 'Voltage moyen',
            'frequence_moyenne': 'Fréquence moyenne'
        }
        
        for key, value in kpis.items():
            if key in kpi_labels:
                label = kpi_labels[key]
                if key in ["autonomie", "ratio_renewables"]:
                    f.write(f"| {label} | {value:.2f} | % |\n")
                elif key in ["consommation_totale", "production_totale", "production_battery", "production_pv", "production_fc", "pertes"]:
                    f.write(f"| {label} | {value:.2f} | kWh |\n")
                elif key in ["pic_consommation", "pic_production"]:
                    f.write(f"| {label} | {value:.2f} | kW |\n")
                elif key == "voltage_moyen":
                    f.write(f"| {label} | {value:.2f} | V |\n")
                elif key == "frequence_moyenne":
                    f.write(f"| {label} | {value:.2f} | Hz |\n")

        f.write(f"\n## Informations\n\n")
        f.write(f"- **Nombre de points de données:** {data.count()}\n")
        f.write(f"- **Période d'analyse:** {start_date} au {end_date}\n")
        f.write(f"- **Format:** {config.format.upper()}\n")

    return f"reports/{filename}"


def generate_csv_report(config, kpis, data, start_date, end_date):
    """Generate CSV report"""
    filename = f"report_{config.id}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.csv"
    reports_dir = os.path.join(settings.MEDIA_ROOT, "reports")
    os.makedirs(reports_dir, exist_ok=True)
    file_path = os.path.join(reports_dir, filename)

    with open(file_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["# Rapport:", config.name])
        writer.writerow(["# Période:", f"{start_date} au {end_date}"])
        writer.writerow(["# Type:", config.get_report_type_display()])
        writer.writerow(["# Généré le:", timezone.now().strftime("%d/%m/%Y à %H:%M")])
        writer.writerow(["# Nombre de points:", data.count()])
        writer.writerow([])
        writer.writerow(["KPI", "Valeur", "Unité"])
        
        kpi_labels = {
            'consommation_totale': 'Consommation totale',
            'production_totale': 'Production totale',
            'production_battery': 'Production batterie',
            'production_pv': 'Production PV',
            'production_fc': 'Production FC',
            'autonomie': 'Autonomie',
            'pertes': 'Pertes',
            'pic_consommation': 'Pic de consommation',
            'pic_production': 'Pic de production',
            'ratio_renewables': 'Ratio renouvelables',
            'voltage_moyen': 'Voltage moyen',
            'frequence_moyenne': 'Fréquence moyenne'
        }
        
        for key, value in kpis.items():
            if key in kpi_labels:
                label = kpi_labels[key]
                if key in ["autonomie", "ratio_renewables"]:
                    writer.writerow([label, f"{value:.2f}", "%"])
                elif key in ["consommation_totale", "production_totale", "production_battery", "production_pv", "production_fc", "pertes"]:
                    writer.writerow([label, f"{value:.2f}", "kWh"])
                elif key in ["pic_consommation", "pic_production"]:
                    writer.writerow([label, f"{value:.2f}", "kW"])
                elif key == "voltage_moyen":
                    writer.writerow([label, f"{value:.2f}", "V"])
                elif key == "frequence_moyenne":
                    writer.writerow([label, f"{value:.2f}", "Hz"])

    return f"reports/{filename}"


# ---------------------------------------------------------------------
# Maintenance Task
# ---------------------------------------------------------------------
@shared_task(queue='reports')
def cleanup_old_reports(days=30):
    """Delete reports older than X days"""
    cutoff_date = timezone.now() - timedelta(days=days)
    old_reports = GeneratedReport.objects.filter(generated_at__lt=cutoff_date)
    
    # Delete files first
    for report in old_reports:
        if report.file:
            try:
                if os.path.exists(report.file.path):
                    os.remove(report.file.path)
            except (AttributeError, OSError):
                pass
    
    count, _ = old_reports.delete()
    return f"🧹 Deleted {count} old reports"