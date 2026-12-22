from celery import shared_task
from django.core.mail import send_mail
from django.conf import settings


@shared_task
def send_application_creation_email(recipient_email, job_title):
    # Send an application creation email asynchronously
    subject = f"Application Submitted: {job_title}"
    message = f"Your application for {job_title} has been submitted."
    sender = settings.DEFAULT_FROM_EMAIL
    recipient_list = [recipient_email]

    send_mail(subject, message, sender, recipient_list)


@shared_task
def send_application_status_change_notification(application_id):
    # Send an application status change email asynchronously
    from .models import Application

    try:
        application = Application.objects.get(pk=application_id)
        subject = f"Application Status Update: {application.job.title}"
        message = f"Your application for {application.job.title} has been {application.status}."
        sender = settings.DEFAULT_FROM_EMAIL
        recipient_list = [application.job_seeker.user.email]
        
        # Send email to the job seeker
        send_mail(subject, message, sender, recipient_list)

    except Application.DoesNotExist:
        pass
