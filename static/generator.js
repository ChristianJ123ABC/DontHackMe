//COPY BUTTON (password / passphrase generator)
//Clipboard API: https://developer.mozilla.org/en-US/docs/Web/API/Clipboard/writeText
//Replaces alert('Copied to clipboard'). It was an alert box that takes over the page and has to be closed first
//The status text is read out by screen readers without moving the user's focus
const copyButton = document.getElementById("copyButton");
const copyStatus = document.getElementById("copyStatus");
const result = document.getElementById("result");

if (copyButton) { //only on the page after a password has been generated
    copyButton.addEventListener("click", function () {
        navigator.clipboard.writeText(result.value)
            .then(function () {
                copyStatus.textContent = "Copied to clipboard";
            })
            .catch(function () { //the clipboard only works on https or localhost
                copyStatus.textContent = "Copy failed. Select the text and copy it yourself";
            });
    });
}