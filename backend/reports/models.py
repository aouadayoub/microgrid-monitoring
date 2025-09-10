# backend/reports/models.py
import os
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from django.core.validators import FileExtensionValidator


class ReportConfiguration(models.Model):
    REPORT_FORMAT_CHOICES = [
        ('pdf', 'PDF'),
        ('md', 'Markdown'),
        ('csv', 'CSV'),
    ]
    
    REPORT_TYPE_CHOICES = [
        ('kpi', 'KPI Summary'),
        ('electrical', 'Electrical Metrics'),
        ('production', 'Production Analysis'),
        ('consumption', 'Consumption Analysis'),
        ('comprehensive', 'Comprehensive Report'),
    ]
    
    DATE_RANGE_CHOICES = [
        ('today', 'Today'), 
        ('yesterday', 'Yesterday'),
        ('last_7_days', 'Last 7 Days'),
        ('last_30_days', 'Last 30 Days'),
        ('this_month', 'This Month'),
        ('custom', 'Custom')
    ]
    
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    report_type = models.CharField(max_length=20, choices=REPORT_TYPE_CHOICES)
    format = models.CharField(max_length=10, choices=REPORT_FORMAT_CHOICES)
    include_charts = models.BooleanField(default=True)
    date_range = models.CharField(
        max_length=20, 
        default='last_7_days', 
        choices=DATE_RANGE_CHOICES
    )
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-created_at']
        verbose_name = "Report Configuration"
        verbose_name_plural = "Report Configurations"
    
    def __str__(self):
        return f"{self.name} ({self.get_report_type_display()})"

    def clean(self):
        """Validate that custom date range has both start and end dates"""
        from django.core.exceptions import ValidationError
        
        if self.date_range == 'custom':
            if not self.start_date or not self.end_date:
                raise ValidationError(
                    "Start date and end date are required for custom date range."
                )
            if self.start_date > self.end_date:
                raise ValidationError(
                    "Start date must be before end date."
                )


class GeneratedReport(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('processing', 'Processing'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
    ]
    
    configuration = models.ForeignKey(
        ReportConfiguration, 
        on_delete=models.CASCADE,
        related_name='generated_reports'
    )
    file = models.FileField(
        upload_to='reports/', 
        null=True, 
        blank=True,
        validators=[FileExtensionValidator(allowed_extensions=['pdf', 'md', 'csv'])]
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    generated_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(blank=True)
    
    class Meta:
        ordering = ['-generated_at']
        verbose_name = "Generated Report"
        verbose_name_plural = "Generated Reports"
    
    @property
    def file_url(self):
        """Get the URL for the file if it exists"""
        if self.file and hasattr(self.file, 'url'):
            return self.file.url
        return None
    
    @property
    def file_size(self):
        """Get the file size in bytes"""
        if self.file:
            try:
                return self.file.size
            except (AttributeError, OSError):
                return None
        return None
    
    @property
    def file_name(self):
        """Get the filename without path"""
        if self.file:
            return os.path.basename(self.file.name)
        return None
    
    def delete(self, *args, **kwargs):
        """Override delete to also remove the file"""
        if self.file:
            try:
                if os.path.exists(self.file.path):
                    os.remove(self.file.path)
            except (AttributeError, OSError):
                pass  # File may not exist or be accessible
        super().delete(*args, **kwargs)
    
    def __str__(self):
        return f"Report {self.id} - {self.configuration.name} ({self.status})"