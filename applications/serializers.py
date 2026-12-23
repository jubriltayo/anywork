from rest_framework import serializers
from django.utils import timezone
from .models import Application
from users.models import JobSeeker
from resumes.models import Resume

class ApplicationSerializer(serializers.ModelSerializer):
    # Include nested job seeker details
    job_seeker_details = serializers.SerializerMethodField()
    
    # Include nested resume details
    resume_details = serializers.SerializerMethodField()
    job_details = serializers.SerializerMethodField()
    
    class Meta:
        model = Application
        fields = [
            'application_id', 
            'job_seeker', 
            'job_seeker_details',
            'job',
            'job_details',
            'resume', 
            'resume_details',
            'cover_letter', 
            'status', 
            'applied_at'
        ]
        read_only_fields = ['application_id', 'applied_at', 'job_seeker']

    def get_job_seeker_details(self, obj):
        """Get job seeker details for the application"""
        job_seeker = obj.job_seeker
        return {
            'first_name': job_seeker.first_name,
            'last_name': job_seeker.last_name,
            'full_name': f"{job_seeker.first_name} {job_seeker.last_name}",
            'phone_number': job_seeker.phone_number,
            'email': job_seeker.user.email
        }

    def get_resume_details(self, obj):
        """Get resume details for the application"""
        resume = obj.resume
        if resume and resume.file_path:
            # Build absolute URL for the file
            request = self.context.get('request')
            file_url = None
            if request:
                file_url = request.build_absolute_uri(resume.file_path.url)
            return {
                'resume_id': resume.resume_id,
                'file_url': file_url,
                'file_name': f'{obj.job_seeker.first_name}_{obj.job_seeker.last_name}_resume.pdf',
                'uploaded_at': resume.uploaded_at
            }
        return None

    def validate_resume(self, resume):
        if resume.job_seeker.user != self.context['request'].user or resume.removed_at:
            raise serializers.ValidationError("Resume not found.")
        return resume

    def get_job_details(self, obj):
        return {'title': obj.job.title, 'company': obj.job.employer.company_name}

    def validate_job(self, job):
        if not job.is_active or (job.expires_at and job.expires_at <= timezone.now()):
            raise serializers.ValidationError("Applications are closed for this job.")
        return job
