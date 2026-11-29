// Reveal the toggle only when JavaScript is available.
for (const toggle of document.querySelectorAll("[data-password-toggle]")) {
    const password = document.getElementById(toggle.dataset.passwordToggle);
    toggle.parentElement.hidden = false;
    toggle.addEventListener("change", () => {
        password.type = toggle.checked ? "text" : "password";
    });
}

// Submit the existing Flask form when the customer changes a cart field.
for (const field of document.querySelectorAll("[data-submit-on-change]")) {
    field.addEventListener("change", () => field.form.requestSubmit());
}
