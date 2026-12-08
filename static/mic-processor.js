class KakaMicrophone extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frameSize = Math.round(sampleRate / 50);
    this.frame = new Float32Array(this.frameSize);
    this.offset = 0;
    this.enabled = false;
    this.port.onmessage = ({ data }) => {
      this.enabled = data;
      this.offset = 0;
    };
  }

  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!this.enabled || !channel) return true;

    for (let index = 0; index < channel.length;) {
      const count = Math.min(channel.length - index, this.frameSize - this.offset);
      this.frame.set(channel.subarray(index, index + count), this.offset);
      index += count;
      this.offset += count;
      if (this.offset === this.frameSize) {
        this.port.postMessage(this.frame, [this.frame.buffer]);
        this.frame = new Float32Array(this.frameSize);
        this.offset = 0;
      }
    }
    return true;
  }
}

registerProcessor("kaka-microphone", KakaMicrophone);
