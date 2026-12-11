(() => {
  const form = document.getElementById("loginForm");
  if (!form) return;
  const notice = document.getElementById("loginNotice");
  const button = document.getElementById("loginButton");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    notice.textContent = "Sign-in is not enabled yet. The secure /api/admin/auth/login endpoint must be implemented and configured before this portal can authenticate an administrator.";
    button.disabled = true;
    button.textContent = "Backend connection required";
  });
  const logout = document.getElementById("logoutButton");
  if (logout) logout.addEventListener("click", () => {
    document.getElementById("dashboardView").hidden = true;
    document.getElementById("loginView").hidden = false;
  });
})();