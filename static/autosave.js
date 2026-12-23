// Shopping list: save as soon as a box is ticked. Without JavaScript, the button does it.
const form = document.querySelector('[data-autosave]');
const status = form.querySelector('[data-status]');
form.querySelector('button').hidden = true;
let last = Promise.resolve();

form.addEventListener('change', () => {
    const body = new URLSearchParams(new FormData(form));
    // One request at a time, so that the latest state is saved last
    last = last.then(async () => {
        try {
            const response = await fetch(form.action, { method: 'POST', body });
            if (!response.ok || !response.url.includes('/courses')) throw new Error();
            status.textContent = 'Liste enregistrée.';
        } catch {
            status.textContent = "La liste n'a pas pu être enregistrée. Rechargez la page.";
        }
    });
});
