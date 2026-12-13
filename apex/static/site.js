// Otevírá a zavírá mobilní navigaci a přepočítává odhad ceny při změně termínu ve formuláři.
const menu = document.querySelector(".menu");
const navigation = document.querySelector("#navigation");
const compact = window.matchMedia("(max-width: 760px)");

function adjustMenu() {
  menu.hidden = !compact.matches;
  navigation.hidden = compact.matches;
  menu.setAttribute("aria-expanded", "false");
}
menu.addEventListener("click", () => {
  navigation.hidden = !navigation.hidden;
  menu.setAttribute("aria-expanded", String(!navigation.hidden));
});
compact.addEventListener("change", adjustMenu);
adjustMenu();

const quoteForm = document.querySelector("[data-quote]");
if (quoteForm) {
  const start = quoteForm.elements.start_date;
  const end = quoteForm.elements.end_date;
  const dailyPrice = Number(quoteForm.elements.quoted_price.value);
  const output = quoteForm.querySelector(".quote");
  const money = new Intl.NumberFormat("cs-CZ", {
    style: "currency",
    currency: "CZK",
    maximumFractionDigits: 0,
  });

  function updateQuote() {
    const days = (end.valueAsNumber - start.valueAsNumber) / 86_400_000;
    output.textContent = days > 0
      ? `${days} × ${money.format(dailyPrice)} = ${money.format(dailyPrice * days)}`
      : `${money.format(dailyPrice)} za den`;
  }

  start.addEventListener("input", updateQuote);
  end.addEventListener("input", updateQuote);
  updateQuote();
}
