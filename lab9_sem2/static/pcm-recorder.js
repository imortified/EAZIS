class PcmRecorder extends AudioWorkletProcessor {
    constructor({ processorOptions }) {
        super();
        this.samples = new Int16Array(sampleRate * processorOptions.maxSeconds);
        this.length = 0;
        this.finished = false;
        this.port.onmessage = () => this.finish();
    }

    finish() { // Передать записанные отсчёты в интерфейс один раз.
        if (this.finished) return;
        this.finished = true;
        const samples = this.samples.subarray(0, this.length);
        this.port.postMessage(samples, [samples.buffer]);
    }

    process(inputs) { // Преобразовать монофонический поток микрофона в PCM 16 бит.
        if (this.finished) return false;
        const input = inputs[0][0];
        if (!input) return true;
        const count = Math.min(input.length, this.samples.length - this.length);
        for (let i = 0; i < count; i++) {
            const value = Math.max(-1, Math.min(1, input[i]));
            this.samples[this.length++] = Math.round(value * (value < 0 ? 32768 : 32767));
        }
        if (this.length < this.samples.length) return true;
        this.finish();
        return false;
    }
}

registerProcessor("pcm-recorder", PcmRecorder);
