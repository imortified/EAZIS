const form = document.querySelector("#editor");
const text = document.querySelector("#text");
const count = document.querySelector("#text-count");
const generate = document.querySelector("#generate");
const status = document.querySelector("#status");
const result = document.querySelector("#result");
const audio = document.querySelector("#audio");
const download = document.querySelector("#download");
const details = document.querySelector("#audio-details");
const examples = JSON.parse(document.querySelector("#example-data").textContent);
const settings = ["speaker", "speed", "volume", "pause"];
let audioUrl = null;
let requestNumber = 0;
const seconds = new Intl.NumberFormat("ru", { maximumFractionDigits: 2 });

function showStatus(message = "", error = false) { // Сообщить о ходе синтеза или об ошибке.
    status.textContent = message;
    status.hidden = !message;
    status.classList.toggle("error", error);
}

function updateCount() {
    count.textContent = `${text.value.length} / ${text.maxLength}`;
}

function clearResult() { // Остановить старую запись при изменении текста или настроек.
    requestNumber += 1;
    audio.pause();
    audio.removeAttribute("src");
    download.removeAttribute("href");
    if (audioUrl) {
        URL.revokeObjectURL(audioUrl);
        audioUrl = null;
    }
    result.hidden = true;
    showStatus();
}

text.addEventListener("input", () => {
    updateCount();
    clearResult();
});

document.querySelector("#clear").addEventListener("click", () => {
    text.value = "";
    updateCount();
    clearResult();
    text.focus();
});

document.querySelectorAll("[data-example]").forEach((button) => {
    button.addEventListener("click", () => {
        text.value = examples[Number(button.dataset.example)].text;
        updateCount();
        clearResult();
        text.focus();
    });
});

for (const name of settings) {
    const input = form.elements[name];
    input.addEventListener("input", () => {
        const output = document.querySelector(`#${name}-value`);
        if (output) output.value = `${input.value} ${input.dataset.unit}`;
        clearResult();
    });
}

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearResult();
    const current = requestNumber;
    const payload = { text: text.value, speaker: form.elements.speaker.value };
    for (const name of ["speed", "volume", "pause"]) {
        payload[name] = Number(form.elements[name].value);
    }
    generate.disabled = true;
    generate.textContent = "Синтезирую…";
    showStatus("Подготавливаю запись.");
    try {
        const response = await fetch(form.action, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        if (!response.ok) {
            const body = await response.json().catch(() => ({}));
            throw new Error(body.error || "Запись не получена. Повторите попытку.");
        }
        const wav = await response.blob();
        if (current !== requestNumber) return;
        audioUrl = URL.createObjectURL(wav);
        audio.src = audioUrl;
        download.href = audioUrl;
        const duration = Number(response.headers.get("X-Audio-Duration"));
        const elapsed = Number(response.headers.get("X-Generation-Time"));
        details.textContent = `Длительность ${seconds.format(duration)} с · Синтез ${seconds.format(elapsed)} с`;
        result.hidden = false;
        showStatus();
        audio.play().catch(() => {
            if (current === requestNumber) showStatus("Нажмите кнопку воспроизведения в плеере.");
        });
    } catch (error) {
        if (current === requestNumber) showStatus(error.message, true);
    } finally {
        generate.disabled = false;
        generate.textContent = "Озвучить текст";
    }
});

updateCount();
