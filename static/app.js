// 1. Ask before removing a task from a day
document.querySelectorAll("form.confirm-delete").forEach(function (form) {
  form.addEventListener("submit", function (event) {
    if (!confirm("Remove this task from the day?")) {
      event.preventDefault();
    }
  });
});

// 2. In the planner, choosing a task fills in its usual duration
const taskSelect = document.getElementById("activity-select");
if (taskSelect) {
  const hoursInput = document.getElementById("plan-hours");
  const minsInput = document.getElementById("plan-mins");

  function fillDuration() {
    const option = taskSelect.options[taskSelect.selectedIndex];
    if (!option) return;
    const minutes = parseInt(option.dataset.minutes || "0", 10);
    hoursInput.value = Math.floor(minutes / 60);
    minsInput.value = minutes % 60;
  }
  taskSelect.addEventListener("change", fillDuration);
}

// 3. On the daily update page, keep the done total live and offer "mark all as planned"
function updateDoneTotal() {
  const totalEl = document.getElementById("done-total");
  if (!totalEl) return;
  let total = 0;
  document.querySelectorAll("tr.entry-row").forEach(function (row) {
    const h = parseInt(row.querySelector(".done-hours").value, 10) || 0;
    const m = parseInt(row.querySelector(".done-mins").value, 10) || 0;
    total += h * 60 + m;
  });
  totalEl.textContent = Math.floor(total / 60) + " h " + (total % 60) + " min";
}

document.querySelectorAll(".done-hours, .done-mins").forEach(function (input) {
  input.addEventListener("input", updateDoneTotal);
});

const fillButton = document.getElementById("fill-planned");
if (fillButton) {
  fillButton.addEventListener("click", function () {
    document.querySelectorAll("tr.entry-row").forEach(function (row) {
      const planned = parseInt(row.dataset.planned, 10);
      row.querySelector(".done-hours").value = Math.floor(planned / 60);
      row.querySelector(".done-mins").value = planned % 60;
    });
    updateDoneTotal();
  });
}

// 4. Flash messages fade out after 5 seconds
document.querySelectorAll(".flash").forEach(function (el) {
  setTimeout(function () { el.classList.add("fade"); }, 5000);
});