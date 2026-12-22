import sys, time, glob, os
import numpy as np, soundfile as sf
TASH = "وَنُسَارِعُ إِلَى القَوْلِ بِأَنَّ الدَّوَافِعَ المُكْتَسَبَةَ لَا تَنْشَأُ مِنْ عَدَمٍ، بَلْ تَقُومُ عَلَى أَكْتَافِ الدَّوَافِعِ وَالِاسْتِعْدَادَاتِ الفِطْرِيَّةِ، وَتَنْبُتُ فِي ثَنَايَاهَا تَحْتَ تَأْثِيرِ العَوَامِلِ الِاجْتِمَاعِيَّةِ. هَذَا يَمِيلُ إِلَى القِرَاءَةِ، وَذَاكَ إِلَى الرَّسْمِ. هَذَا يَتُوقُ إِلَى أَنْ يُصْبِحَ طَبِيبًا، وَذَاكَ يَصْبُو إِلَى أَنْ يَكُونَ سَائِقَ سَيَّارَةٍ."
import re
BARE = re.sub("[\u064b-\u0652]", "", TASH)
which = sys.argv[1]; os.makedirs("out", exist_ok=True)
def save(name, wav, sr, t):
    wav = np.asarray(wav, np.float32).squeeze(); sf.write(f"out/{name}.wav", wav, sr)
    print("made", name, "seconds", round(len(wav) / sr, 1), "took", round(time.time() - t), flush=True)
if which == "omnivoice":
    import torch
    from omnivoice import OmniVoice
    m = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="cpu", dtype=torch.float32)
    for name, text in (("bare", BARE), ("tash", TASH)):
        t = time.time(); torch.manual_seed(7)
        save(f"omnivoice-{name}", m.generate(text=text, instruct="male, middle-aged, low pitch", num_step=32)[0], 24000, t)
elif which == "voxcpm":
    from voxcpm import VoxCPM
    m = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False)
    for name, text in (("bare", BARE), ("tash", TASH)):
        t = time.time(); import torch; torch.manual_seed(42)
        save(f"voxcpm-{name}", m.generate(text="(A middle-aged Arab man, deep warm calm voice, narrating an audiobook in clear Modern Standard Arabic, unhurried)" + text, cfg_value=2.0, inference_timesteps=10), m.tts_model.sample_rate, t)
elif which == "silma":
    import silma_tts
    from silma_tts.api import SilmaTTS
    ref = glob.glob(os.path.join(list(silma_tts.__path__)[0], "**/ar.ref.24k.wav"), recursive=True)[0]
    m = SilmaTTS()
    for name, text in (("bare", BARE), ("tash", TASH)):
        t = time.time()
        wav, sr, _ = m.infer(ref_file=ref, ref_text="ويدقق النظر في القرآن الكريم وسائر الكتب السماوية ويتبع مسالك الرسل العظام عليهم الصلاة والسلام.", gen_text=text, file_wave="x.wav", seed=7, speed=1)
        save(f"silma-{name}", wav, sr, t)
elif which == "habibi":
    import subprocess, habibi_tts
    ref = glob.glob(os.path.join(list(habibi_tts.__path__)[0], "assets/MSA.*"))[0]
    t = time.time()
    subprocess.run(["habibi-tts_infer-cli", "--dialect", "MSA", "--ref_audio", ref, "--ref_text", "كان اللعيب حاضرًا في العديد من الأنشطة والفعاليات المرتبطة بكأس العالم، مما سمح للجماهير بالتفاعل معه والتقاط الصور التذكارية.", "--gen_text", BARE, "-o", "h"], check=True)
    f = [p for p in glob.glob("h/**/*.wav", recursive=True)][0]; w, sr = sf.read(f); save("habibi-bare", w, sr, t)
