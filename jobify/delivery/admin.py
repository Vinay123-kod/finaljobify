from django.contrib import admin

from .models import Customer, JobNotification, AppliedJob, SavedJob

class JobNotificationAdmin(admin.ModelAdmin):
    list_display = ("job_title", "company_name", "source", "employment_type", "job_location", "job_status")
    list_filter = ("source", "employment_type", "job_status")
    search_fields = ("job_title", "company_name", "required_skills", "external_id")


# Register your models here.
admin.site.register(Customer)
admin.site.register(JobNotification, JobNotificationAdmin)
admin.site.register(SavedJob)
admin.site.register(AppliedJob)