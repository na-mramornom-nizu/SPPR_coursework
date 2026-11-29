from django.contrib import admin

from .models import AuditEvent, Calculation, Premise, Scenario


@admin.register(Premise)
class PremiseAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "city", "rent", "is_demo")
    list_filter = ("city", "is_demo")
    search_fields = ("name", "address", "owner__username")


@admin.register(Scenario)
class ScenarioAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "city", "updated_at")
    search_fields = ("name", "owner__username")


@admin.register(Calculation)
class CalculationAdmin(admin.ModelAdmin):
    list_display = ("id", "scenario_name", "owner", "status", "created_at")
    readonly_fields = tuple(field.name for field in Calculation._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("event_type", "owner", "created_at")
    readonly_fields = tuple(field.name for field in AuditEvent._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
