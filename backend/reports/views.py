import os
from rest_framework import generics, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.http import HttpResponse, Http404
from django.conf import settings
from .models import ReportConfiguration, GeneratedReport
from .serializers import ReportConfigurationSerializer, GeneratedReportSerializer
from .tasks import generate_report_task


class ReportConfigurationListCreate(generics.ListCreateAPIView):
    """
    ## API View for Report Configuration

    This view handles the listing and creation of `ReportConfiguration` objects.

    **Endpoints:**
    * `GET /configurations/`: Lists all report configurations for the authenticated user.
    * `POST /configurations/`: Creates a new report configuration.

    **Permissions:**
    * Requires `IsAuthenticated` permission.
    """
    serializer_class = ReportConfigurationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        """
        Filters the queryset to only show report configurations created by the current user.
        """
        return ReportConfiguration.objects.filter(created_by=self.request.user).order_by('-created_at')

    def perform_create(self, serializer):
        """
        Saves the new report configuration, assigning the current user as the creator.
        """
        serializer.save(created_by=self.request.user)

    def create(self, request, *args, **kwargs):
        """Override to provide better error handling"""
        try:
            return super().create(request, *args, **kwargs)
        except Exception as e:
            return Response(
                {'error': f'Failed to create configuration: {str(e)}'}, 
                status=status.HTTP_400_BAD_REQUEST
            )


class ReportConfigurationRetrieveUpdateDestroy(generics.RetrieveUpdateDestroyAPIView):
    """
    ## API View for Single Report Configuration

    This view provides detailed operations on a single `ReportConfiguration` object.

    **Endpoints:**
    * `GET /configurations/{id}/`: Retrieves a specific report configuration.
    * `PUT /configurations/{id}/`: Updates a specific report configuration.
    * `DELETE /configurations/{id}/`: Deletes a specific report configuration.

    **Permissions:**
    * Requires `IsAuthenticated` permission.
    """
    serializer_class = ReportConfigurationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        """
        Ensures users can only access their own report configurations.
        """
        return ReportConfiguration.objects.filter(created_by=self.request.user)

    def update(self, request, *args, **kwargs):
        """Override to provide better error handling"""
        try:
            return super().update(request, *args, **kwargs)
        except Exception as e:
            return Response(
                {'error': f'Failed to update configuration: {str(e)}'}, 
                status=status.HTTP_400_BAD_REQUEST
            )

    def destroy(self, request, *args, **kwargs):
        """Override to provide better error handling"""
        try:
            return super().destroy(request, *args, **kwargs)
        except Exception as e:
            return Response(
                {'error': f'Failed to delete configuration: {str(e)}'}, 
                status=status.HTTP_400_BAD_REQUEST
            )


class GeneratedReportList(generics.ListAPIView):
    """
    ## API View for Generated Reports

    This view lists all `GeneratedReport` objects for the authenticated user.

    **Endpoint:**
    * `GET /reports/generated/`: Lists all generated reports.

    **Permissions:**
    * Requires `IsAuthenticated` permission.
    """
    serializer_class = GeneratedReportSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        """
        Filters the queryset to show only reports linked to configurations owned by the current user.
        """
        return GeneratedReport.objects.filter(
            configuration__created_by=self.request.user
        ).order_by('-generated_at')


class GeneratedReportRetrieve(generics.RetrieveDestroyAPIView):
    """
    ## API View for Single Generated Report

    This view retrieves and deletes a single `GeneratedReport` object.

    **Endpoints:**
    * `GET /reports/{id}/`: Retrieves a specific generated report.
    * `DELETE /reports/{id}/`: Deletes a specific generated report.

    **Permissions:**
    * Requires `IsAuthenticated` permission.
    """
    serializer_class = GeneratedReportSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        """
        Ensures users can only access their own generated reports.
        """
        return GeneratedReport.objects.filter(configuration__created_by=self.request.user)

    def destroy(self, request, *args, **kwargs):
        """Override to clean up files when deleting reports"""
        try:
            report = self.get_object()
            
            # Delete the file if it exists
            if report.file:
                try:
                    if os.path.exists(report.file.path):
                        os.remove(report.file.path)
                except (AttributeError, OSError) as e:
                    # Log the error but don't fail the deletion
                    print(f"Warning: Could not delete file {report.file}: {e}")
            
            # Delete the database record
            report.delete()
            
            return Response(status=status.HTTP_204_NO_CONTENT)
            
        except Exception as e:
            return Response(
                {'error': f'Failed to delete report: {str(e)}'}, 
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class ReportGenerationView(generics.CreateAPIView):
    """
    ## API View to Start Report Generation

    This view is responsible for initiating the asynchronous report generation process.

    **Endpoint:**
    * `POST /generate/`: Starts a new report generation task.

    **Request Body:**
    * `config_id`: The ID of the `ReportConfiguration` to use for generating the report.

    **Permissions:**
    * Requires `IsAuthenticated` permission.
    """
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        """
        Handles the POST request to start a report generation.

        It creates a new `GeneratedReport` record with a 'pending' status and
        enqueues a Celery task to handle the actual file generation.
        """
        config_id = request.data.get('config_id')

        if not config_id:
            return Response(
                {'error': 'config_id is required'}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # Verify the configuration exists and belongs to the user
            config = ReportConfiguration.objects.get(
                id=config_id, 
                created_by=request.user
            )

            # Create a new generated report record
            report = GeneratedReport.objects.create(
                configuration=config,
                status='pending'
            )

            # Start the Celery task
            try:
                generate_report_task.delay(report.id)
            except Exception as celery_error:
                # If Celery task fails to start, update report status
                report.status = 'failed'
                report.error_message = f'Failed to start background task: {str(celery_error)}'
                report.save()
                return Response({
                    'error': 'Failed to start report generation task',
                    'report_id': report.id
                }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

            return Response({
                'status': 'Report generation started',
                'report_id': report.id,
                'message': 'Your report is being generated in the background'
            }, status=status.HTTP_202_ACCEPTED)

        except ReportConfiguration.DoesNotExist:
            return Response(
                {'error': 'Report configuration not found or not owned by user'}, 
                status=status.HTTP_404_NOT_FOUND
            )
        except Exception as e:
            return Response(
                {'error': f'Failed to start report generation: {str(e)}'}, 
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class DownloadReportView(generics.GenericAPIView):
    """
    API View to Download a Generated Report
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        report_id = request.GET.get('report_id')
        if not report_id:
            return Response({'error': 'report_id query parameter is required'}, 
                          status=status.HTTP_400_BAD_REQUEST)

        try:
            report = GeneratedReport.objects.get(
                id=report_id, 
                configuration__created_by=request.user
            )
            
            if report.status != 'completed':
                return Response({'error': 'Report is not yet completed'}, 
                              status=status.HTTP_400_BAD_REQUEST)

            if not report.file:
                return Response({'error': 'Report file not found'}, 
                              status=status.HTTP_404_NOT_FOUND)

            # Construire le chemin complet du fichier
            file_path = os.path.join(settings.MEDIA_ROOT, report.file.name)
            
            # Vérifier si le fichier existe
            if not os.path.exists(file_path):
                return Response({'error': 'Report file does not exist on disk'}, 
                              status=status.HTTP_404_NOT_FOUND)

            # Déterminer le type de contenu
            content_type_map = {
                'pdf': 'application/pdf',
                'csv': 'text/csv',
                'md': 'text/markdown'
            }
            
            format_ext = report.configuration.format.lower()
            content_type = content_type_map.get(format_ext, 'application/octet-stream')
            
            # Créer le nom de fichier
            clean_name = "".join(c for c in report.configuration.name if c.isalnum() or c in (' ', '-', '_')).rstrip()
            file_name = f"{clean_name}.{format_ext}"
            
            # Lire et servir le fichier
            try:
                with open(file_path, 'rb') as f:
                    file_content = f.read()
                    
                response = HttpResponse(file_content, content_type=content_type)
                response['Content-Disposition'] = f'attachment; filename="{file_name}"'
                response['Content-Length'] = len(file_content)
                return response
                
            except IOError as e:
                return Response({'error': f'Error reading file: {str(e)}'}, 
                              status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        except GeneratedReport.DoesNotExist:
            return Response({'error': 'Report not found or not owned by user'}, 
                          status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({'error': f'An error occurred: {str(e)}'}, 
                          status=status.HTTP_500_INTERNAL_SERVER_ERROR)