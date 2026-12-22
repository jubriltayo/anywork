from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
import uuid

from users.models import JobSeeker
from jobs.models import Job
from resumes.models import Resume
from notifications.models import Notification



class Application(models.Model):
    APPLICATION_STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('reviewed', 'Reviewed'),
        ('rejected', 'Rejected'),
        ('accepted', 'Accepted'),
    ]

    application_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job_seeker = models.ForeignKey(JobSeeker, on_delete=models.CASCADE, related_name='applications')
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name='applications')
    resume = models.ForeignKey(Resume, on_delete=models.RESTRICT, related_name='applications')
    cover_letter = models.TextField()
    status = models.CharField(max_length=20, choices=APPLICATION_STATUS_CHOICES, default='pending')
    applied_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'Applications'
        ordering = ['-applied_at']
        constraints = [
            models.UniqueConstraint(
                fields=['job_seeker', 'job'],
                name='unique_application_per_job'
            )
        ]

    def save(self, *args, **kwargs):
        # Fetch the old status before saving (if application exists)
        old_status = None
        if self.pk:
            try:
                old_status = Application.objects.get(pk=self.pk).status
            except Application.DoesNotExist:
                pass

        # save the application
        super().save(*args, **kwargs)

        # Check if status has changed
        if old_status is not None and old_status != self.status and self.status != 'pending':
            # Create a notification for the job seeker
            Notification.objects.create(
                user=self.job_seeker.user,
                message=f"Your application for {self.job.title} has been {self.status}"
            )

            # Trigger task to send an email notification
            from utils.async_handler import run_task
            from .tasks import send_application_status_change_notification
            run_task(send_application_status_change_notification, self.application_id)

    def __str__(self):
        return f"Application {self.application_id} for {self.job}"

@receiver(post_delete, sender=Application)
def delete_unused_resume(sender, instance, **kwargs):
    resume = Resume.objects.filter(pk=instance.resume_id, removed_at__isnull=False).first()
    if resume and not resume.applications.exists():
        resume.delete()
