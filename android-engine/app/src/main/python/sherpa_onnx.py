"""detect.py 가 쓰는 sherpa_onnx 파이썬 기능만 안드로이드용 sherpa-onnx(Kotlin) 로 이어 줌."""
from collections import namedtuple
import numpy as np
from java import jarray, jclass, jfloat

__version__ = 'android'
Result = namedtuple('Result', 'text timestamps tokens')
Event = namedtuple('Event', 'name index prob')
_made = {}                            # 모델은 앱이 켜져 있는 동안 한 번만 읽음

def _class(name): return jclass('com.k2fsa.sherpa.onnx.' + name)

class _Stream:
    result = None
    def __init__(self, s): self.s = s
    def accept_waveform(self, rate, x):
        self.s.acceptWaveform(jarray(jfloat)(np.ascontiguousarray(x, np.float32)), int(rate))

class OfflineRecognizer:
    def __init__(self, r): self.r = r

    @classmethod
    def from_sense_voice(cls, model, tokens, num_threads=1, language='', use_itn=False, provider='cpu'):
        key = (model, tokens, num_threads, language, use_itn)
        if key not in _made:
            sense = _class('OfflineSenseVoiceModelConfig')()
            sense.setModel(model); sense.setLanguage(language); sense.setUseInverseTextNormalization(use_itn)
            m = _class('OfflineModelConfig')()
            m.setSenseVoice(sense); m.setTokens(tokens); m.setNumThreads(int(num_threads)); m.setProvider(provider)
            c = _class('OfflineRecognizerConfig')(); c.setModelConfig(m)
            _made[key] = cls(_class('OfflineRecognizer')(None, c))
        return _made[key]

    def create_stream(self): return _Stream(self.r.createStream())

    def decode_stream(self, st):
        self.r.decode(st.s)
        r = self.r.getResult(st.s)
        st.result = Result(str(r.getText()), list(r.getTimestamps()), [str(t) for t in r.getTokens()])
        st.s.release()                # 네이티브 메모리는 바로 돌려줌

def AudioTaggingModelConfig(ced='', num_threads=1, provider='cpu'):
    m = _class('AudioTaggingModelConfig')()
    m.setCed(ced); m.setNumThreads(int(num_threads)); m.setProvider(provider)
    return m

def AudioTaggingConfig(model, labels='', top_k=5):
    c = _class('AudioTaggingConfig')()
    c.setModel(model); c.setLabels(labels); c.setTopK(int(top_k))
    return c

class AudioTagging:
    def __init__(self, config):
        self.top_k = config.getTopK()
        key = (str(config.getModel().getCed()), str(config.getLabels()), self.top_k)
        if key not in _made: _made[key] = _class('AudioTagging')(None, config)
        self.t = _made[key]

    def create_stream(self): return _Stream(self.t.createStream())

    def compute(self, st):
        found = [Event(str(e.getName()), e.getIndex(), e.getProb()) for e in self.t.compute(st.s, self.top_k)]
        st.s.release()
        return found
