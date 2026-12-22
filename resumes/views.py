from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from .models import Resume
from .serializers import ResumeSerializer


class ResumeViewSet(viewsets.ModelViewSet):
    queryset = Resume.objects.all()
    serializer_class = ResumeSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def perform_create(self, serializer):
        user = self.request.user
        if user.role != 'job_seeker':
            raise PermissionDenied("Only job seekers can upload resumes.")
        if not hasattr(user, 'job_seeker'):
            raise PermissionDenied("Job seeker profile not found. Please complete your profile first.")
        serializer.save(job_seeker=user.job_seeker)

    def get_queryset(self):
        if not self.request.user.is_authenticated:
            return Resume.objects.none()
        return Resume.objects.filter(job_seeker__user=self.request.user, removed_at__isnull=True)
