from django.conf import settings
from django.contrib.auth import get_user_model, authenticate
from django.db import IntegrityError
from rest_framework.exceptions import ValidationError, AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.tokens import RefreshToken

from .models import JobSeeker, Employer

User = get_user_model()


def create_user(email, password, role, **extra_fields):
    """
    Create a new user and their role specific profile (JobSeeker or Employer)
    """
    if role not in [role[0] for role in User.USER_ROLE]:
        raise ValidationError({"error": "Invalid role"})
    
    try:
        user = User.objects.create_user(email=email, password=password, role=role, **extra_fields)
        
        if role == 'job_seeker':
            JobSeeker.objects.create(user=user, **extra_fields)
        elif role == 'employer':
            Employer.objects.create(user=user, **extra_fields)
        
        return user
    except IntegrityError:
        raise ValidationError({"error": "A user with this email already exists."})
    except Exception as e:
        raise ValidationError({"error": str(e)})


def generate_tokens_for_user(user):
    """
    Utility function to generate tokens for a user
    """
    try:
        token = RefreshToken.for_user(user)
        return {
            "accessToken": str(token.access_token),
            "refreshToken": str(token)
        }
    except Exception as e:
        raise ValidationError({"error": f"Failed to generate tokens: {str(e)}"})


def authenticate_user(email, password):
    """
    Standard function to authenticate a user
    """
    user = authenticate(email=email, password=password)
    if user is None:
        raise AuthenticationFailed("Invalid credentials")
    if not user.is_active:
        raise AuthenticationFailed("User is inactive")
    return user


def set_auth_cookie(response, access_token):
    response.set_cookie(
        settings.AUTH_COOKIE,
        access_token,
        max_age=int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds()),
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
        path="/",
    )


def clear_auth_cookie(response):
    response.delete_cookie(
        settings.AUTH_COOKIE,
        path="/",
        samesite=settings.AUTH_COOKIE_SAMESITE,
    )


class CookieJWTAuthentication(JWTAuthentication):
    """
    Reads the access token from the cookie. Falls back to the Authorization header so Swagger keeps working.
    """
    def authenticate(self, request):
        if self.get_header(request):
            return super().authenticate(request)
        raw_token = request.COOKIES.get(settings.AUTH_COOKIE)
        if raw_token is None:
            return None
        try:
            validated = self.get_validated_token(raw_token)
            return self.get_user(validated), validated
        except AuthenticationFailed:
            return None  # stale cookie: treat as logged out
