"""One-shot process using ATLAS ZERO's existing ElevenLabsVoiceProviderRC2.
Never import or call outside of explicit authorization from GUI.
"""
import sys
from pathlib import Path

def main():
    if len(sys.argv)!=5:
        raise ValueError('Expected repo, voice_id, text_path, output_path')
    repo, voice, text_path, output_path=sys.argv[1:]
    sys.path.insert(0,str(Path(repo)/'src'))
    from az_enterprise.core.elevenlabs_voice_provider_rc2 import ElevenLabsVoiceProviderRC2
    provider=ElevenLabsVoiceProviderRC2(voice_id=voice,model_id='eleven_multilingual_v2',
        output_format='mp3_44100_128',maximum_attempts=1)
    result=provider.synthesize(text=Path(text_path).read_text(encoding='utf-8'),
        output_path=Path(output_path))
    if result.get('readiness_scope') != 'AUDIO_SIGNAL_ONLY':
        raise RuntimeError('Unexpected provider result readiness')
    print('AUDIO_SIGNAL_VALID')

if __name__=='__main__':
    main()
