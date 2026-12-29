"""Isolated SQLite database CRUD and model constraint tests."""

from django.db import IntegrityError
import pytest

from delivery.models import AppliedJob, Customer, Job, JobNotification, SavedJob


@pytest.mark.django_db
def test_customer_crud_operations():
    customer = Customer.objects.create(
        username="charlie",
        password="pw",
        email="charlie@test.com",
        mobile="1112223334",
        address="Pune",
    )
    fetched = Customer.objects.get(id=customer.id)
    assert fetched.username == "charlie"

    fetched.address = "Mumbai"
    fetched.save()
    fetched.refresh_from_db()
    assert fetched.address == "Mumbai"

    fetched.delete()
    with pytest.raises(Customer.DoesNotExist):
        Customer.objects.get(id=customer.id)


@pytest.mark.django_db
def test_job_notification_alias_and_crud():
    assert Job is JobNotification

    created = JobNotification.objects.create(
        job_title="DevOps Engineer",
        company_name="Cloud Nine",
        job_description="Maintain CI/CD pipelines.",
        job_role="DevOps",
        required_skills="Docker, Linux",
        experience_required="2 years",
        job_location="Remote",
        salary_package="14 LPA",
    )
    assert created.employment_type == "Full-Time"
    assert created.job_status == "Active"
    assert created.number_of_openings == 1
    assert created.source == "Local"

    created.job_status = "Closed"
    created.save()
    assert Job.objects.get(id=created.id).job_status == "Closed"

    created.delete()
    assert JobNotification.objects.count() == 0


@pytest.mark.django_db
def test_job_notification_external_id_must_be_unique():
    JobNotification.objects.create(
        external_id="unique-ext-1",
        job_title="Role A",
        company_name="Co A",
        job_description="Desc",
        job_role="Role",
        required_skills="Python",
        experience_required="1 year",
        job_location="Berlin",
        salary_package="50k EUR",
    )
    with pytest.raises(IntegrityError):
        JobNotification.objects.create(
            external_id="unique-ext-1",
            job_title="Role B",
            company_name="Co B",
            job_description="Desc",
            job_role="Role",
            required_skills="SQL",
            experience_required="2 years",
            job_location="Munich",
            salary_package="60k EUR",
        )


@pytest.mark.django_db
def test_saved_job_str_and_cascade_delete(customer, job, saved_job):
    assert str(saved_job) == f"{customer.username} saved {job.job_title}"
    assert customer.saved_jobs.count() == 1

    job.delete()
    assert SavedJob.objects.filter(id=saved_job.id).count() == 0


@pytest.mark.django_db
def test_applied_job_str_and_cascade_delete(customer, job, applied_job):
    assert str(applied_job) == f"{customer.username} applied for {job.job_title}"
    assert customer.applied_jobs.count() == 1

    customer.delete()
    assert AppliedJob.objects.filter(id=applied_job.id).count() == 0
