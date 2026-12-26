document.addEventListener("DOMContentLoaded", () => {
  const eventSelect = document.getElementById("event_id");
  if (!eventSelect) return;

  const quantityInput = document.getElementById("quantity");
  const paymentMethods = document.getElementById("payment-methods");
  const mpesaFields = document.getElementById("mpesa-fields");
  const phoneInput = document.getElementById("phone_number");
  const totalLabel = document.getElementById("total-price");
  const cardNotice = document.getElementById("card-notice");
  const submitButton = document.getElementById("submit-booking");
  const paymentInputs = [...document.querySelectorAll('input[name="payment_method"]')];

  function updateBooking() {
    const selected = eventSelect.selectedOptions[0];
    const price = Number(selected?.dataset.price || 0);
    const paid = price > 0;
    const selectedMethod = document.querySelector('input[name="payment_method"]:checked')?.value;
    const available = paymentInputs.length > 0;
    paymentMethods.hidden = !paid;
    mpesaFields.hidden = !paid || selectedMethod !== "mpesa";
    cardNotice.hidden = !paid || selectedMethod !== "pesapal";
    phoneInput.required = paid && selectedMethod === "mpesa";
    totalLabel.textContent = paid
      ? `Total: KES ${(price * Number(quantityInput.value || 1)).toLocaleString()}`
      : "Total: Free";
    submitButton.disabled = paid && !available;
    submitButton.textContent = !paid
      ? "Confirm free booking"
      : !available
        ? "Paid checkout unavailable"
        : selectedMethod === "pesapal"
          ? "Continue to secure card checkout"
          : "Continue to M-Pesa";
  }

  eventSelect.addEventListener("change", updateBooking);
  quantityInput.addEventListener("input", updateBooking);
  paymentInputs.forEach((input) => input.addEventListener("change", updateBooking));
  updateBooking();
});
