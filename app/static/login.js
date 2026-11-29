(function () {
  var params = new URLSearchParams(window.location.search);
  var error = params.get("error");
  if (!error) return;
  var box = document.getElementById("login-error");
  box.textContent = error === "locked"
    ? "Too many sign-in attempts. Please wait 15 minutes and try again."
    : "The username or password is not correct.";
  box.hidden = false;
})();
