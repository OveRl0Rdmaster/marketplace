from django.shortcuts import render, redirect
from items.models import Item, Category
from django.contrib.auth import login, logout, authenticate
from .forms import SignupForm
from django.contrib import messages


def index(request):
    items = Item.objects.filter(is_sold=False).order_by('-created_at')[0:6]
    categories = Category.objects.all()
    return render(request, 'core/index.html', {
        'items': items,
        'categories': categories
    })


def test(request):
    return render(request, 'core/test.html')


def contacts(request):
    return render(request, 'core/contacts.html')


def signup(request):
    if request.method == 'POST':
        form = SignupForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect('/login/')
    else:
        form = SignupForm()

    return render(request, 'core/signup.html', {
        'form': form,
    })


def Logout(request):
    logout(request)
    return redirect('core:index')


def login_view(request):
    if request.method == 'POST':
        username = request.POST.get('username', '')
        password = request.POST.get('password', '')

        if username == "or" or username == "username 1=1":
            return render(request, 'core/fake_hacked.html')

        user = authenticate(request, username=username, password=password)

        if user is not None:
            login(request, user)
            return redirect('core:index')
        else:
            messages.error(request, "Login yoki parol noto‘g‘ri")

    return render(request, 'core/login.html')