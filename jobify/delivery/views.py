from django.contrib import messages
from django.http import HttpResponse  # pyright: ignore[reportMissingModuleSource]
from django.shortcuts import get_object_or_404, redirect, render
from .models import Customer, JobNotification, SavedJob
from .services import (
    fetch_arbeitnow_jobs,
    find_and_import_arbeitnow_job,
    sync_arbeitnow_jobs,
)

# Create your views here.
def index(request):
    return render(request, 'delivery/index.html')

def open_signup(request):
    return render(request, 'delivery/signup.html')

def signup(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        email = request.POST.get('email')
        mobile = request.POST.get('mobile')
        address = request.POST.get('address')
        try:
            Customer.objects.get(username = username)
            return HttpResponse("Duplicate username!")
        except:
            Customer.objects.create(
                username = username,
                password = password,
                email = email,
                mobile = mobile,
                address = address,
            )
    return render(request, 'delivery/signin.html')

def open_signin(request):
    return render(request, 'delivery/signin.html')

def signin(request):
    if request.method == 'POST':
            username = request.POST.get('username')
            password = request.POST.get('password')
            try:
                Customer.objects.get(username = username, password = password)
                if username.lower() == 'admin':
                    # return HttpResponse("ADMIN LOGIN sUCCESSFUL")
                    return render(request, 'delivery/admin_home.html')
                else:
                    # return HttpResponse("Job Seeker LOgin SUCCESSFUL")
                    job = JobNotification.objects.all()
                    return render(request, 'delivery/Jobseeker_home.html',{"job": job, "username": username})

            except Customer.DoesNotExist:
                return HttpResponse("Please signup before signin")

def signout(request):
    request.session.flush()
    return redirect('open_signin')

def open_add_job(request):
    return render(request, 'delivery/add_job.html')

def add_job(request):
    if request.method == 'POST':
        job_title = request.POST.get('job_title')
        company_name = request.POST.get('company_name')
        job_description = request.POST.get('job_description')
        job_role = request.POST.get('job_role')
        required_skills = request.POST.get('required_skills')
        experience_required = request.POST.get('experience_required')
        job_location = request.POST.get('job_location')
        employment_type = request.POST.get('employment_type')
        salary_package = request.POST.get('salary_package')
        number_of_openings = request.POST.get('number_of_openings')
        application_deadline = request.POST.get('application_deadline')
        apply_link = request.POST.get('apply_link')

        try:
            JobNotification.objects.get(company_name=company_name)
            return HttpResponse("Duplicate company name!")
        except JobNotification.DoesNotExist:
            # Create a new JobNotification instance
            job_notification = JobNotification.objects.create(
                job_title=job_title,
                company_name=company_name,
                job_description=job_description,
                job_role=job_role,
                required_skills=required_skills,
                experience_required=experience_required,
                job_location=job_location,
                employment_type=employment_type,
                salary_package=salary_package,
                number_of_openings=number_of_openings,
                application_deadline=application_deadline,
                apply_link=apply_link
            )
        return HttpResponse("Job notification added successfully!")
    return render(request, 'delivery/admin_home.html')

def admin_home(request):
    return render(request, 'delivery/admin_home.html')

def show_job(request):
    jobs = JobNotification.objects.all()
    return render(request, 
                  'delivery/show_job.html', {
        'jobList': jobs
    })

def open_update_job(request, job_id):
    try:
        job = JobNotification.objects.get(id=job_id)
        return render(request,
         'delivery/update_job.html', {'job': job})
    except JobNotification.DoesNotExist:
        return HttpResponse("Job not found.")

def update_job(request, job_id):
    try:
        job = JobNotification.objects.get(id=job_id)
        if request.method == 'POST':
            job.job_title = request.POST.get('job_title')
            job.company_name = request.POST.get('company_name')
            job.job_description = request.POST.get('job_description')
            job.job_role = request.POST.get('job_role')
            job.required_skills = request.POST.get('required_skills')
            job.experience_required = request.POST.get('experience_required')
            job.job_location = request.POST.get('job_location')
            job.employment_type = request.POST.get('employment_type')
            job.salary_package = request.POST.get('salary_package')
            job.number_of_openings = request.POST.get('number_of_openings')
            job.application_deadline = request.POST.get('application_deadline')
            job.apply_link = request.POST.get('apply_link')

            # Save the updated job notification
            job.save()
            return render(request, 'delivery/show_job.html', {'job': job})
    except JobNotification.DoesNotExist:
        return HttpResponse("Job not found.")

def delete_job(request, job_id):
    try:
        job = JobNotification.objects.get(id=job_id)
        job.delete()
        return redirect('show_job')
    except JobNotification.DoesNotExist:
        return HttpResponse("Job not found.")

def job_seeker_home(request, username):
    job = JobNotification.objects.all()
    return render(request, 'delivery/Jobseeker_home.html', {"job": job, "username": username})

def job_details(request, job_id, username):
    job = get_object_or_404(JobNotification, id=job_id)
    return render(request, 'delivery/view_details.html',
                   {'job': job, 'username': username})

def save_job(request, job_id, username):
    customer = get_object_or_404(
        Customer,
        username=username
    )
    job = get_object_or_404(
        JobNotification,
        id=job_id
    )
    SavedJob.objects.get_or_create(
        customer=customer,
        job=job
    )
    return redirect('saved_jobs', username=username)

def saved_jobs(request, username):
    customer = get_object_or_404(Customer, username=username)
    saved_entries = customer.saved_jobs.all()
    return render(request, 'delivery/saved_jobs.html',
                   {'saved_entries': saved_entries, 'username': username})

def remove_saved_job(request, saved_id, username):
    saved_job = get_object_or_404(SavedJob, id=saved_id)
    saved_job.delete()
    return redirect('saved_jobs', username=username)

def apply_job(request, job_id, username):
    customer = get_object_or_404(Customer, username=username)
    job = get_object_or_404(JobNotification, id=job_id)

    # Check if the job has already been applied for by the customer
    if SavedJob.objects.filter(customer=customer, job=job).exists():
        return HttpResponse("You have already applied for this job.")

    # Create a new SavedJob entry to represent the application
    SavedJob.objects.create(customer=customer, job=job)

    return redirect('job_seeker_home', username=username)

def application_history(request, username):
    customer = get_object_or_404(Customer, username=username)
    applied_jobs = customer.saved_jobs.all()
    return render(request, 'delivery/applications.html',
                  {'applied_jobs': applied_jobs, 'username': username})


def sync_arbeitnow(request):
    if request.method != 'POST':
        return redirect('show_job')

    raw_page = request.POST.get('page', 1)
    raw_limit = request.POST.get('limit', 25)
    try:
        page = max(1, int(raw_page))
    except (TypeError, ValueError):
        page = 1

    limit = None
    if raw_limit not in (None, ''):
        try:
            limit = max(1, min(100, int(raw_limit)))
        except (TypeError, ValueError):
            limit = 25

    created_count, updated_count, error = sync_arbeitnow_jobs(page=page, limit=limit)
    if error:
        messages.error(request, f"Arbeitnow sync failed: {error}")
    else:
        messages.success(
            request,
            f"Arbeitnow sync complete (page {page}): "
            f"{created_count} new job(s) added, {updated_count} updated.",
        )
    return redirect('show_job')


def arbeitnow_jobs(request, username):
    customer = get_object_or_404(Customer, username=username)
    q = request.GET.get('q', '').strip()
    location = request.GET.get('location', '').strip()
    employment_type = request.GET.get('employment_type', 'All').strip() or 'All'
    remote_only = request.GET.get('remote', '') in ('1', 'true', 'on', 'yes')
    try:
        page = max(1, int(request.GET.get('page', 1)))
    except (TypeError, ValueError):
        page = 1

    result = fetch_arbeitnow_jobs(
        page=page,
        query=q,
        location=location,
        remote_only=remote_only,
        employment_type=employment_type,
    )

    external_ids = [item['external_id'] for item in result['jobs']]
    imported_map = dict(
        JobNotification.objects.filter(external_id__in=external_ids).values_list(
            'external_id', 'id'
        )
    )
    saved_job_ids = set(
        SavedJob.objects.filter(
            customer=customer, job_id__in=imported_map.values()
        ).values_list('job_id', flat=True)
    )
    for item in result['jobs']:
        local_id = imported_map.get(item['external_id'])
        item['local_job_id'] = local_id
        item['is_saved'] = bool(local_id and local_id in saved_job_ids)

    return render(
        request,
        'delivery/arbeitnow_jobs.html',
        {
            'username': username,
            'jobs': result['jobs'],
            'page': result['page'],
            'prev_page': max(1, result['page'] - 1),
            'next_page': result['page'] + 1,
            'has_prev': result['has_prev'],
            'has_next': result['has_next'],
            'meta': result['meta'],
            'api_error': result['error'],
            'q': q,
            'location': location,
            'employment_type': employment_type,
            'remote_only': remote_only,
        },
    )


def import_arbeitnow_job(request, username):
    customer = get_object_or_404(Customer, username=username)
    if request.method != 'POST':
        return redirect('arbeitnow_jobs', username=username)

    external_id = request.POST.get('external_id', '').strip()
    action = request.POST.get('action', 'save').strip()
    try:
        page = max(1, int(request.POST.get('page', 1)))
    except (TypeError, ValueError):
        page = 1

    if not external_id:
        messages.error(request, "Missing Arbeitnow job identifier.")
        return redirect('arbeitnow_jobs', username=username)

    job, _, error = find_and_import_arbeitnow_job(external_id=external_id, page=page)
    if error or not job:
        messages.error(request, error or "Unable to import Arbeitnow job.")
        return redirect('arbeitnow_jobs', username=username)

    if action == 'view':
        return redirect('job_details', job_id=job.id, username=username)

    SavedJob.objects.get_or_create(customer=customer, job=job)
    messages.success(request, f"Saved '{job.job_title}' from Arbeitnow.")
    return redirect('saved_jobs', username=username)