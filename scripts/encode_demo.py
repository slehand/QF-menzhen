"""Combine real browser capture with time-aligned Mandarin narration."""
import json
import subprocess
from pathlib import Path

import imageio_ffmpeg

ROOT=Path(__file__).resolve().parents[1]
R=ROOT/".runtime/video"
T=json.loads((R/"timeline.json").read_text(encoding="utf-8"))
OUT=ROOT/"deliverables/青枫门诊系统演示.mp4"


def main():
    voice = R/"narrate.ps1"
    voice.write_text("""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$rows = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'timeline.json') -Encoding UTF8 -Raw | ConvertFrom-Json
foreach ($row in $rows) {
    $s = [System.Speech.Synthesis.SpeechSynthesizer]::new()
    try {
        $s.SelectVoice('Microsoft Huihui Desktop')
        $s.Rate = 1
        $s.SetOutputToWaveFile((Join-Path $PSScriptRoot ($row.number + '.wav')))
        $s.Speak($row.speech)
    } finally { $s.Dispose() }
}
""",encoding="utf-8")
    subprocess.run(["powershell.exe","-NoProfile","-ExecutionPolicy","Bypass","-File",str(voice)],check=True)
    inputs=[]
    filters=[]
    for ix,item in enumerate(T,1):
        inputs += ["-i",str(R/(item["number"]+".wav"))]
        offset=round(item["second"]*1000)+500
        filters.append(f"[{ix}:a]adelay={offset}:all=1[a{ix}]")
    labels="".join(f"[a{i}]" for i in range(1,len(T)+1))
    filters.append(f"{labels}amix=inputs={len(T)}:normalize=0,alimiter=limit=0.9,apad[narration]")
    cmd=[imageio_ffmpeg.get_ffmpeg_exe(),"-y","-hide_banner","-loglevel","warning",
         "-i",str(R/"screen.webm"),*inputs,"-filter_complex",";".join(filters),
         "-map","0:v","-map","[narration]","-c:v","libx264","-preset","veryfast","-crf","20",
         "-pix_fmt","yuv420p","-c:a","aac","-b:a","128k","-movflags","+faststart","-shortest",str(OUT)]
    subprocess.run(cmd,check=True)
    ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
    inspection=subprocess.run([ffmpeg,"-hide_banner","-i",str(OUT)],text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT).stdout
    (ROOT/"deliverables/evidence/video-check.txt").write_text(inspection,encoding="utf-8")
    print(OUT,OUT.stat().st_size)


if __name__ == "__main__":
    main()
