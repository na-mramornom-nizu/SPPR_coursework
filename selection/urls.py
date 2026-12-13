from django.urls import path

from . import views

app_name = "selection"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("guide/", views.guide, name="guide"),
    path("accounts/register/", views.register, name="register"),
    path("premises/", views.premises, name="premises"),
    path("premises/new/", views.premise_form, name="premise_create"),
    path("premises/<int:pk>/", views.premise_detail, name="premise_detail"),
    path("premises/<int:pk>/edit/", views.premise_form, name="premise_update"),
    path("premises/<int:pk>/delete/", views.premise_delete, name="premise_delete"),
    path("scenarios/", views.scenarios, name="scenarios"),
    path("scenarios/new/", views.scenario_form, name="scenario_create"),
    path("scenarios/<int:pk>/", views.scenario_detail, name="scenario_detail"),
    path("scenarios/<int:pk>/edit/", views.scenario_form, name="scenario_update"),
    path("scenarios/<int:pk>/delete/", views.scenario_delete, name="scenario_delete"),
    path("scenarios/<int:pk>/calculate/", views.calculate, name="calculate"),
    path("results/", views.results, name="results"),
    path("results/<int:pk>/", views.result_detail, name="result_detail"),
    path("results/<int:pk>/export/", views.result_csv, name="result_csv"),
    path("demo/", views.demo, name="demo"),
]
