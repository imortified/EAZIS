const config = JSON.parse(document.querySelector("#config").textContent);
const language = document.querySelector("#language");
const sample = document.querySelector("#sample");
const file = document.querySelector("#file");
const fileLabel = document.querySelector("#file-label");
const start = document.querySelector("#start");
const stop = document.querySelector("#stop");
const demo = document.querySelector("#play-demo");
const audio = document.querySelector("#audio");
const status = document.querySelector("#status");
const result = document.querySelector("#result");
const transcript = document.querySelector("#transcript");
const reaction = document.querySelector("#reaction");
const details = document.querySelector("#details");
const essayNote = document.querySelector("#essay-note");
const showFull = document.querySelector("#show-full");
const operations = Array.from(document.querySelectorAll('input[name="operation"]'));
const seconds = new Intl.NumberFormat("ru", { maximumFractionDigits: 2 });
let currentEssay = "prince";
let inputUrl;
let recording;

function showStatus(message = "", error = false) { // Сообщить о записи, анализе или ошибке.
    status.textContent = message;
    status.hidden = !message;
    status.classList.toggle("error", error);
}

function setBusy(busy) {
    for (const control of [start, demo, file, language, sample, ...operations]) {
        control.disabled = busy;
    }
    fileLabel.classList.toggle("disabled", busy);
}

function renderEssay(introOnly = false) { // Показать выбранный текст целиком или только первый абзац.
    const essay = config.essays[currentEssay];
    document.querySelector("#essay-heading").textContent = essay.title;
    document.querySelector("#essay-author").textContent = essay.author;
    const nodes = (introOnly ? essay.paragraphs.slice(0, 1) : essay.paragraphs).map((text) => {
        const paragraph = document.createElement("p");
        paragraph.textContent = text;
        return paragraph;
    });
    document.querySelector("#essay-text").replaceChildren(...nodes);
    showFull.hidden = !introOnly;
    essayNote.hidden = true;
}

function execute(operation) { // Выполнить операцию над открытым сочинением и вернуть уведомление.
    if (Object.hasOwn(config.essays, operation)) {
        currentEssay = operation;
        renderEssay();
        return `Открыто сочинение «${config.essays[currentEssay].title}».`;
    }
    if (operation === "intro") {
        renderEssay(true);
        return "Показано вступление к открытому сочинению.";
    }
    if (operation === "words") {
        const text = config.essays[currentEssay].paragraphs.join(" ");
        const count = (text.match(/[\p{L}\p{N}]+(?:[’'\-][\p{L}\p{N}]+)*/gu) || []).length;
        const message = `Количество слов в полном сочинении «${config.essays[currentEssay].title}» — ${count}.`;
        essayNote.textContent = message;
        essayNote.hidden = false;
        return message;
    }
    return "";
}

function updateLanguage() { // Обновить список произносимых фраз и готовых записей.
    const selected = language.value;
    document.querySelectorAll("[data-phrase]").forEach((item) => {
        item.lang = selected;
        item.textContent = config.phrases[selected][item.dataset.phrase][0];
    });
    const items = Object.entries(config.phrases[selected])
        .filter(([operation]) => selected === "fr" || operation === "words")
        .map(([operation, phrases]) => new Option(phrases[0], `${selected}-${operation}`));
    if (selected === "fr") items.push(new Option("Фрагмент сочинения", "fr-essay"));
    sample.replaceChildren(...items);
    result.hidden = true;
    showStatus();
    clearAudio();
}

function clearAudio() {
    audio.pause();
    audio.removeAttribute("src");
    audio.load();
    if (inputUrl) URL.revokeObjectURL(inputUrl);
    inputUrl = null;
    audio.hidden = true;
}

function showAudio(blob) {
    clearAudio();
    inputUrl = URL.createObjectURL(blob);
    audio.src = inputUrl;
    audio.hidden = false;
}

async function recognize(blob) { // Передать WAV серверу и применить только подтверждённую им операцию.
    if (blob.size > config.max_bytes) throw new Error("Запись слишком большая.");
    showAudio(blob);
    result.hidden = true;
    showStatus("Распознаю речь…");
    const form = new FormData();
    form.set("audio", blob, "input.wav");
    form.set("language", language.value);
    form.set("enabled", JSON.stringify(operations.filter(item => item.checked).map(item => item.value)));
    const response = await fetch(config.api_url, { method: "POST", body: form });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Речь не удалось распознать.");
    transcript.lang = language.value;
    transcript.textContent = data.transcript || "—";
    reaction.textContent = data.status === "matched" ? execute(data.operation) : data.message;
    reaction.dataset.status = data.status;
    details.textContent = `Запись ${seconds.format(data.duration)} с · Обработка ${seconds.format(data.elapsed)} с`;
    result.hidden = false;
    showStatus();
}

async function analyze(getAudio) {
    setBusy(true);
    result.hidden = true;
    showStatus("Подготавливаю запись…");
    try {
        await recognize(await getAudio());
    } catch (error) {
        showStatus(error.message || "Речь не удалось распознать.", true);
    } finally {
        setBusy(false);
    }
}

function makeWav(samples, sampleRate) { // Записать заголовок WAV и отсчёты PCM.
    if (!samples.length) throw new Error("Запись пустая. Начните запись, произнесите фразу и остановите её.");
    const dataSize = samples.length * 2;
    const bytes = new ArrayBuffer(44 + dataSize);
    const view = new DataView(bytes);
    for (const [offset, label] of [[0, "RIFF"], [8, "WAVEfmt "], [36, "data"]]) {
        for (let i = 0; i < label.length; i++) view.setUint8(offset + i, label.charCodeAt(i));
    }
    view.setUint32(4, bytes.byteLength - 8, true);
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    view.setUint32(40, dataSize, true);
    for (let i = 0; i < samples.length; i++) view.setInt16(44 + 2 * i, samples[i], true);
    return new Blob([bytes], { type: "audio/wav" });
}

start.addEventListener("click", async () => {
    setBusy(true);
    clearAudio();
    result.hidden = true;
    showStatus("Ожидаю разрешение на использование микрофона…");
    let stream;
    let context;
    try {
        if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext || !window.AudioWorkletNode) {
            throw new Error("Запись недоступна в этом браузере. Используйте Edge, Chrome или загрузите WAV.");
        }
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        context = new AudioContext();
        await context.audioWorklet.addModule(config.pcm_url);
        await context.resume();
        const source = context.createMediaStreamSource(stream);
        const node = new AudioWorkletNode(context, "pcm-recorder", {
            channelCount: 1,
            channelCountMode: "explicit",
            processorOptions: { maxSeconds: config.max_seconds },
        });
        const session = { stream, context, source, node, captureTimer: null, stopTimer: null };
        recording = session;
        node.port.onmessage = ({ data: samples }) => {
            if (recording !== session) return;
            finishRecording(session);
            analyze(() => makeWav(samples, context.sampleRate));
        };
        node.onprocessorerror = () => failRecording(session);
        for (const track of stream.getAudioTracks()) track.addEventListener("ended", stopRecording, { once: true });
        // Узел отправляет звук в буфер, а на обычный аудиовыход подаёт тишину.
        source.connect(node).connect(context.destination);
        start.hidden = true;
        stop.hidden = false;
        stop.disabled = false;
        stop.focus();
        showStatus("Идёт запись. Произнеси фразу и нажми «Остановить и распознать».");
        session.captureTimer = setTimeout(stopRecording, config.max_seconds * 1000);
    } catch (error) {
        if (recording?.context === context && recording) {
            finishRecording(recording);
        } else {
            stream?.getTracks().forEach(track => track.stop());
            if (context) context.close().catch(() => {});
        }
        const message = error.name === "NotAllowedError" ? "Доступ к микрофону запрещён. Можно загрузить WAV или выбрать пример."
            : error.name === "NotFoundError" ? "Микрофон не найден. Можно загрузить WAV или выбрать пример."
                : context ? "Не удалось начать запись. Проверьте микрофон или загрузите WAV." : error.message;
        showStatus(message, true);
        setBusy(false);
    }
});

function finishRecording(session) {
    recording = null;
    clearTimeout(session.captureTimer);
    clearTimeout(session.stopTimer);
    session.source.disconnect();
    session.node.disconnect();
    session.node.port.close();
    session.stream.getTracks().forEach(track => track.stop());
    session.context.close().catch(() => {});
    stop.hidden = true;
    start.hidden = false;
}

function failRecording(session) {
    if (recording !== session) return;
    finishRecording(session);
    setBusy(false);
    showStatus("Не удалось завершить запись. Повторите попытку или загрузите WAV.", true);
}

function stopRecording() {
    const session = recording;
    if (!session || session.stopTimer) return;
    stop.disabled = true;
    session.stopTimer = setTimeout(() => failRecording(session), 3000);
    session.node.port.postMessage("stop");
}

stop.addEventListener("click", stopRecording);
file.addEventListener("change", () => {
    const selected = file.files[0];
    file.value = "";
    if (selected) analyze(() => selected);
});
demo.addEventListener("click", () => analyze(async () => {
    const response = await fetch(config.demo_url.replace("_sample_", encodeURIComponent(sample.value)));
    if (!response.ok) throw new Error("Не удалось открыть учебную запись.");
    return response.blob();
}));
language.addEventListener("change", updateLanguage);
showFull.addEventListener("click", () => renderEssay());
renderEssay();
updateLanguage();
