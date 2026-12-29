"""The whole product in a real browser: two people, two phones, one deposit.

A click returns before the page it leads to has loaded. So each person's result is
checked with expect(), which waits, before the other person acts on it.
"""

import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def sign_up(page, name):
    page.get_by_label("Name").fill(name)
    page.get_by_label("Email").fill(f"{name.lower()}@example.com")
    page.get_by_label("Password", exact=True).fill("a-long-passphrase")
    page.get_by_label("Password confirmation").fill("a-long-passphrase")
    page.get_by_role("button", name="Create account").click()


def click(page, name, role="button"):
    page.get_by_role(role, name=name).click()


def card(page, name):
    heading = page.get_by_role("heading", name=name, exact=True)
    return page.locator(".item").filter(has=heading)


def both_sign(*pages):
    for page in pages:
        page.reload()
        click(page, "Sign this record")
        expect(page.get_by_text("You have signed this record.")).to_be_visible()


def test_from_sign_up_to_report(new_phone, make_image):
    tenant, landlord = new_phone(), new_phone()

    # The tenant creates the tenancy and invites the landlord.
    tenant.goto("/accounts/signup/")
    sign_up(tenant, "Tara")
    click(tenant, "Add tenancy", "link")
    tenant.get_by_label("Property").fill("Flat 9")
    tenant.get_by_label("Deposit").fill("50000")
    tenant.get_by_label("Tenant").check()
    click(tenant, "Add tenancy")
    click(tenant, "Create invitation link")
    landlord.goto(tenant.get_by_label("Invitation link").input_value())
    click(landlord, "Create an account", "link")
    sign_up(landlord, "Lal")
    click(landlord, "Join as landlord")
    expect(landlord.get_by_role("heading", name="Flat 9")).to_be_visible()
    tenancy_url = landlord.url

    # Move-in: record, submit, dispute, fix, sign.
    tenant.goto(tenancy_url)
    click(tenant, "Move-in", "link")
    form = tenant.locator(".add-item")
    form.get_by_label("Room").fill("Kitchen")
    form.get_by_label("Item").fill("Sink")
    form.get_by_label("Condition").select_option("good")
    click(tenant, "Add item")
    photo = make_image(size=(400, 300)).read()
    card(tenant, "Sink").locator("[type=file]").set_input_files(
        {"name": "sink.jpg", "mimeType": "image/jpeg", "buffer": photo}
    )
    expect(card(tenant, "Sink").locator("img")).to_have_count(1)
    click(tenant, "Submit for review")
    expect(tenant.get_by_text("Submitted. Both sides")).to_be_visible()

    landlord.goto(tenant.url)
    card(landlord, "Sink").get_by_text("Dispute this item").click()
    landlord.get_by_label("What is wrong?").fill("It has a scratch")
    click(landlord, "Raise dispute")
    expect(landlord.get_by_text("1 open dispute.")).to_be_visible()
    click(tenant, "Reopen for changes")
    # Typing and submitting at once must keep the text.
    card(tenant, "Sink").get_by_label("Note").fill("Small scratch")
    click(tenant, "Submit for review")
    expect(tenant.get_by_text("Submitted. Both sides")).to_be_visible()
    expect(card(tenant, "Sink")).to_contain_text("Small scratch")
    landlord.reload()
    click(landlord, "Mark as resolved")
    expect(landlord.get_by_text("resolved.")).to_be_visible()
    both_sign(tenant, landlord)

    # Move-out: a copy of the checklist, changed and signed.
    landlord.goto(tenancy_url)
    click(landlord, "Start move-out inspection")
    expect(card(landlord, "Sink")).to_contain_text("At move-in: Good")
    card(landlord, "Sink").get_by_label("Condition").select_option("damaged")
    click(landlord, "Submit for review")
    expect(landlord.get_by_text("Submitted. Both sides")).to_be_visible()
    tenant.goto(landlord.url)
    both_sign(tenant, landlord)

    # Deductions: propose and accept.
    for page in (landlord, tenant):
        page.goto(tenancy_url)
        click(page, "Comparison", "link")
    landlord.get_by_text("Propose a deduction").click()
    landlord.get_by_label("Amount").fill("2500")
    landlord.get_by_label("Reason").fill("New sink")
    click(landlord, "Propose deduction")
    expect(landlord.get_by_text("₹2,500 deduction")).to_be_visible()
    tenant.reload()
    click(tenant, "Accept ₹2,500")
    expect(tenant.locator(".refund")).to_contain_text("₹47,500")

    # The report, and a check that nothing was altered.
    click(tenant, "Open report", "link")
    expect(tenant.get_by_role("heading", name="Move-out: signed")).to_be_visible()
    expect(tenant.get_by_text("New sink")).to_be_visible()
    assert tenant.evaluate("document.documentElement.scrollWidth") == 390
    tenant.goto(f"{tenancy_url}history/")
    click(tenant, "Verify record")
    expect(tenant.get_by_text("No changes detected")).to_be_visible()


def test_stranger_tries_the_demo(new_phone, settings):
    settings.DEMO_ENABLED = True
    page = new_phone()
    page.goto("/")
    click(page, "Try the demo")
    card(page, "Sink").get_by_text("Dispute this deduction").click()
    card(page, "Sink").get_by_label("Why do you disagree?").fill("The chip was tiny")
    click(page, "Dispute deduction")
    expect(card(page, "Sink")).to_contain_text("The chip was tiny")
    click(page, "Switch to the other side")
    expect(page.get_by_text("You are Vikram Shah")).to_be_visible()
    expect(card(page, "Sink")).to_contain_text("The chip was tiny")
    click(page, "Open report", "link")
    expect(page.get_by_role("heading", name="Condition report")).to_be_visible()
