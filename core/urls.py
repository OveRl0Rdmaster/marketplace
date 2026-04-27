from django.urls import path
from . import views
from .forms import LoginForm
from django.contrib.auth import views as auth_views
from .views import Logout
app_name = 'core'

urlpatterns = [
    path('',views.index, name='index'),
    path('contacts/', views.contacts, name='contacts'),
    path('signup/', views.signup, name='signup'),
    # path('login/', views.login_view, name='login'),
    path('login/', views.login_view, name='login'),
    # path('login/',auth_views.LoginView.as_view(template_name='core/login.html', authentication_form=LoginForm), name="login"),
    path('logout/',Logout,name='logout')
]