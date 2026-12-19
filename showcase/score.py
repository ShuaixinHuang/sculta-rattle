"""Original 160 BPM electronic score, eight beats per shot."""
import numpy as np
import wave

def music():
    sr = 44100
    mix = np.zeros(24*sr)
    rng = np.random.default_rng(43)
    for n in range(256):
        start = round(n*sr*3/32)
        t = np.arange(min(sr//2,len(mix)-start))/sr
        sound = rng.normal(size=len(t))*.055*np.exp(-t*130)
        if n%4 == 0:
            sound += .59*np.sin(2*np.pi*(50*t+2*(1-np.exp(-t*52))))*np.exp(-14*t)
        if n%8 == 4:
            sound += .22*rng.normal(size=len(t))*np.exp(-23*t)
        if n%8 in (0,3,6):
            freq = [55,55,65.41,49,73.42,65.41,82.41,55][n//32]
            sound += .31*np.tanh(2*np.sin(2*np.pi*freq*t))*np.exp(-12*t)*(1-np.exp(-240*t))
        if n%8 in (2,5,7):
            freq = [440,660,880,523.25,659.25,392,587,784][(n//2)%8]
            sound += .095*np.sin(2*np.pi*freq*t)*np.exp(-18*t)
        if n%32 == 0:
            sound += .12*np.sin(2*np.pi*(680*t-600*t*t))*np.exp(-7*t)
        mix[start:start+len(t)] += sound
    # Brief drop, mechanical click and bass tail on the release frame.
    hit = round(4.88*sr)
    mix[hit-sr//3:hit] *= np.linspace(1,.14,sr//3)
    t = np.arange(sr//2)/sr
    click = rng.normal(size=len(t))*np.exp(-145*t) + .6*np.sin(2*np.pi*1830*t)*np.exp(-85*t)
    mix[hit:hit+len(t)] += click + .72*np.sin(2*np.pi*(92*t-65*t*t))*np.exp(-8*t)
    mix[-sr//3:] *= np.linspace(1,0,sr//3)
    with wave.open("build/music.wav","wb") as stream:
        stream.setparams((1,2,sr,0,"NONE",""))
        stream.writeframes((np.tanh(mix)*31000).astype("<i2").tobytes())
