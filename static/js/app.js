/**
 * SCB Banking Dashboard - App JavaScript
 */

// Toast notification
function showToast(message) {
    const toast = document.getElementById('toast');
    if (!toast) return;

    toast.textContent = message;
    toast.classList.add('show');

    setTimeout(() => {
        toast.classList.remove('show');
    }, 2500);
}

// Balance visibility toggle
let balanceVisible = true;

function toggleBalance() {
    const balanceEl = document.getElementById('balanceAmount');
    if (!balanceEl) return;

    balanceVisible = !balanceVisible;
    if (balanceVisible) {
        balanceEl.style.filter = 'none';
    } else {
        balanceEl.style.filter = 'blur(10px)';
    }
}

// Add click-to-toggle on balance
document.addEventListener('DOMContentLoaded', () => {
    const balanceAmount = document.getElementById('balanceAmount');
    if (balanceAmount) {
        balanceAmount.style.cursor = 'pointer';
        balanceAmount.addEventListener('click', toggleBalance);
    }
});
