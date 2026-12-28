"""URL configuration for habit_reward_project."""

from django.contrib import admin
from django.urls import include, path
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import RedirectView


@csrf_exempt
async def telegram_webhook(request):
    """Load the Telegram bot stack on the first webhook request, not at startup."""
    from src.bot.webhook_handler import telegram_webhook as view

    return await view(request)

urlpatterns = [
    path('favicon.ico', RedirectView.as_view(url='/static/favicon.ico', permanent=True)),
    path('admin/', admin.site.urls),
    path('webhook/telegram', telegram_webhook, name='telegram_webhook'),
    # Web interface
    path('auth/', include('src.web.urls_auth')),
    path('', include('src.web.urls')),
]

handler403 = 'src.web.views.auth.rate_limited_view'
