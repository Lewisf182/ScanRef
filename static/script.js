// ── Role tab switching on register page ───────────────────────────────────

document.addEventListener('DOMContentLoaded', function () {
    const tabs = document.querySelectorAll('.role-tab');
    const roleInput = document.getElementById('role-input');
    const handleGroup = document.getElementById('handle-group');
    const locationGroup = document.getElementById('location-group');
    const addressGroup = document.getElementById('address-group');
    const websiteGroup = document.getElementById('website-group');
    const nameLabel = document.getElementById('name-label');
    const submitBtn = document.getElementById('submit-btn');
    const displayName = document.getElementById('display_name');

    if (!tabs.length) return;

    function applyRole(role) {
        tabs.forEach(t => t.classList.toggle('role-tab-active', t.dataset.role === role));
        if (roleInput) roleInput.value = role;

        if (handleGroup)  handleGroup.style.display  = role === 'influencer' ? '' : 'none';
        if (locationGroup) locationGroup.style.display = role === 'business' ? '' : 'none';
        if (addressGroup)  addressGroup.style.display  = role === 'business' ? '' : 'none';
        if (websiteGroup)  websiteGroup.style.display  = role === 'business' ? '' : 'none';

        if (nameLabel) {
            nameLabel.textContent = role === 'business' ? 'Business name' : 'Full name';
        }
        if (displayName) {
            displayName.placeholder = role === 'business' ? 'e.g. The Corner Café' : 'e.g. Lewis Johnson';
        }
        if (submitBtn) {
            const labels = {
                influencer: 'Create influencer account',
                business: 'Register your business',
                customer: 'Create customer account'
            };
            submitBtn.textContent = labels[role] || 'Create account';
        }
    }

    tabs.forEach(tab => {
        tab.addEventListener('click', () => applyRole(tab.dataset.role));
    });

    // Apply initial state if a role is already set
    if (roleInput && roleInput.value) {
        applyRole(roleInput.value);
    }
});

// ── Auto-dismiss flash messages after 5s ──────────────────────────────────

document.addEventListener('DOMContentLoaded', function () {
    const flashes = document.querySelectorAll('.flash');
    flashes.forEach(f => {
        setTimeout(() => {
            f.style.transition = 'opacity 0.4s';
            f.style.opacity = '0';
            setTimeout(() => f.remove(), 400);
        }, 5000);
    });
});

// ── Dynamic social account rows (settings pages) ──────────────────────────

function addSocial() {
    const template = document.getElementById('social-template');
    const list = document.getElementById('socials-list');
    if (!template || !list) return;
    const clone = template.content.cloneNode(true);
    list.appendChild(clone);
}

function removeSocial(btn) {
    const row = btn.closest('.social-row');
    if (row) row.remove();
}
