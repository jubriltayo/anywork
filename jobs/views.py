from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend

from .filters import JobFilter
from .models import Location, Category, Job
from .permissions import IsEmployerReadWrite, IsEmployerWriteOnly
from .search import JobSearchFilter
from .serializers import LocationSerializer, CategorySerializer, JobSerializer
from analytics.utils import track_job_view


class CloseInsteadOfDelete:
    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=['is_active'])


class LocationViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Location.objects.all()
    serializer_class = LocationSerializer
    permission_classes = [AllowAny]


class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [AllowAny]


class JobViewSet(CloseInsteadOfDelete, viewsets.ModelViewSet):
    """
    ViewSet for public job browsing.
    Returns all active jobs for everyone to read.
    """
    serializer_class = JobSerializer
    permission_classes = [IsEmployerWriteOnly]
    filter_backends = [DjangoFilterBackend, JobSearchFilter]
    filterset_class = JobFilter
    search_fields = ['title', 'description', 'location__city', 'location__state', 'location__country', 'category__name']

    def get_queryset(self):
        return Job.objects.filter(is_active=True).select_related('location', 'category', 'employer')

    def perform_create(self, serializer):
        user = self.request.user
        if user.role != 'employer':
            raise PermissionDenied("Only employers can create jobs.")
        serializer.save(employer=user.employer)

    def retrieve(self, request, *args, **kwargs):
        job = self.get_object()
        track_job_view(job)
        return Response(self.get_serializer(job).data)
        # return super().retrieve(request, *args, **kwargs)


class EmployerJobViewSet(CloseInsteadOfDelete, viewsets.ModelViewSet):
    """
    ViewSet for employer to manage their own jobs.
    Returns only jobs created by the authenticated employer.
    """
    serializer_class = JobSerializer
    permission_classes = [IsEmployerReadWrite]
    filter_backends = [DjangoFilterBackend]
    filterset_class = JobFilter

    def get_queryset(self):
        user = self.request.user
        if user.is_authenticated and user.role == 'employer' and hasattr(user, 'employer'):
            return Job.objects.filter(employer=user.employer)
        return Job.objects.none()

    def perform_create(self, serializer):
        user = self.request.user
        serializer.save(employer=user.employer)
