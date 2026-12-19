


//TEST PAGES SCRIPTS (module page "Take the test" button, test question page)

//Start test button (module page and results page). Easy/medium tests take about 10-30 seconds and hard tests up to 4 minutes,
//so the button is disabled after one click. This stops a second click from sending a second request to OpenRouter
//The wait message is put into a role="status" paragraph that is already on the page, so screen readers read it out
//https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html
//Custom data attributes (data-message): https://developer.mozilla.org/en-US/docs/Web/HTML/How_to/Use_data_attributes
const startTestForm = document.getElementById("startTestForm");
const startTestButton = document.getElementById("startTestButton");
const waitMessage = document.getElementById("waitMessage");

if (startTestForm) {
    startTestForm.addEventListener("submit", function () {
        startTestButton.disabled = true;
        waitMessage.textContent = waitMessage.dataset.message;
    });
}

//Answer button (question page). Stops the same answer being sent twice with a double click
const answerForm = document.getElementById("answerForm");
const answerButton = document.getElementById("answerButton");

if (answerForm) {
    answerForm.addEventListener("submit", function () {
        answerButton.disabled = true;
    });
}