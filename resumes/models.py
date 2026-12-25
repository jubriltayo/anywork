from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone
import uuid
import hashlib

from users.models import JobSeeker
from .validators import validate_file_size, validate_file_extension, validate_file_content


def resume_upload_path(instance, filename):
    return f'resumes/{uuid.uuid4().hex}.pdf'


class Resume(models.Model):
    resume_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job_seeker = models.ForeignKey(JobSeeker, on_delete=models.CASCADE, related_name='resumes')
    file_path = models.FileField(
        upload_to=resume_upload_path,
        validators=[validate_file_size, validate_file_extension, validate_file_content]
    )
    checksum = models.CharField(max_length=64)
    original_name = models.CharField(max_length=255, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name_plural = 'Resumes'
        ordering = ['-uploaded_at']
        constraints = [
            models.UniqueConstraint(
                fields=['job_seeker', 'checksum'],
                condition=models.Q(removed_at__isnull=True),
                name='unique_resume_per_seeker'
            )
        ]

    def __str__(self):
        return f"Resume {self.resume_id} for {self.job_seeker}"
    
    def save(self, *args, **kwargs):
        # Calculate file's checksum before saving to avoid duplicate file upload
        if not self.checksum:
            self.checksum = self.calculate_checksum()
        super().save(*args, **kwargs)

    def calculate_checksum(self):
        # Calculate the SHA-256 checksum of the file
        sha256 = hashlib.sha256()
        for chunk in self.file_path.chunks():
            sha256.update(chunk)
        return sha256.hexdigest()

    def delete(self, *args, **kwargs):
        # Hide it if an application still needs the file
        if self.applications.exists():
            self.removed_at = timezone.now()
            self.save(update_fields=['removed_at'])
            return
        return super().delete(*args, **kwargs)

@receiver(post_delete, sender=Resume)
def delete_resume_file(sender, instance, **kwargs):
    storage, name = instance.file_path.storage, instance.file_path.name
    transaction.on_commit(lambda: storage.delete(name))
