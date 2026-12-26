from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.views import RedirectURLMixin
from django.utils.decorators import method_decorator
from django.views.generic import CreateView

from .forms import SignUpForm


@method_decorator(login_not_required, name="dispatch")
class SignUpView(RedirectURLMixin, CreateView):
    """Create an account, sign in, then continue to a safe ?next= (such as an invitation)."""

    form_class = SignUpForm
    template_name = "registration/signup.html"
    next_page = settings.LOGIN_REDIRECT_URL

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object)
        return response

    def get_context_data(self, **kwargs):
        return super().get_context_data(next=self.get_redirect_url(), **kwargs)
