from rest_framework import permissions

class IsJobSeekerOrEmployer(permissions.BasePermission):
    """
    Permission to allow both job seekers and employers with different access levels.
    """
    def has_permission(self, request, view):
        return request.user.role in ['job_seeker', 'employer']

    def has_object_permission(self, request, view, obj):
        # only the applicant can withdraw
        if request.method == 'DELETE':
            return request.user.role == 'job_seeker'
        return True
