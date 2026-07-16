document.addEventListener('click', function (event) {
    const dropdown = document.getElementById('profileDropdown');
    const button = document.getElementById('profileButton');
    if (button && button.contains(event.target)) {
        dropdown?.classList.toggle('active');
        return;
    }
    if (dropdown && !dropdown.contains(event.target)) {
        dropdown.classList.remove('active');
    }
});

const themeToggle = document.getElementById('themeToggle');
if (themeToggle) {
    themeToggle.addEventListener('click', function () {
        document.body.classList.toggle('light-mode');
        localStorage.setItem('gymproTheme', document.body.classList.contains('light-mode') ? 'light' : 'dark');
    });
}

(function () {
    const saved = localStorage.getItem('gymproTheme');
    if (saved === 'light') {
        document.body.classList.add('light-mode');
    }
})();
