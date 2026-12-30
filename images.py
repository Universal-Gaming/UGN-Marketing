"""Optional local Stable Diffusion checkpoint image workflow for ComfyUI."""
import re,secrets,time,uuid
from pathlib import Path

FORMATS={'square':(768,768),'wide':(896,512),'vertical':(512,896),'small':(512,512)}

def checkpoints(comfy):
    folder=Path(comfy)/'models'/'checkpoints'
    if not folder.is_dir():return []
    root=folder.resolve()
    return sorted(p.name for p in folder.glob('*.safetensors') if p.is_file() and p.resolve().is_relative_to(root) and p.stat().st_size>0)

def validate_image(data,comfy):
    if not isinstance(data,dict):raise ValueError('Expected an image request.')
    prompt=data.get('prompt','');negative=data.get('negative','');model=data.get('checkpoint','')
    if not isinstance(prompt,str) or not 3<=len(prompt.strip())<=4000:raise ValueError('Enter a prompt of 3–4000 characters.')
    if not isinstance(negative,str) or len(negative)>2000:raise ValueError('Negative prompt is too long.')
    if model not in checkpoints(comfy):raise ValueError('Choose an installed SD 1.5 or SDXL .safetensors checkpoint.')
    aspect=data.get('aspect','square')
    if aspect not in FORMATS:raise ValueError('Invalid image format.')
    steps=data.get('steps',20)
    if type(steps)!=int or not 8<=steps<=40:raise ValueError('Steps must be 8–40.')
    seed=data.get('seed')
    if seed in ('',None):seed=secrets.randbelow(2**31)
    elif type(seed)==int and 0<=seed<=2**53-1:pass
    elif isinstance(seed,str) and re.fullmatch(r'[0-9]{1,16}',seed) and int(seed)<=2**53-1:seed=int(seed)
    else:raise ValueError('Seed must be a non-negative integer.')
    w,h=FORMATS[aspect]
    return dict(id=uuid.uuid4().hex,kind='image',checkpoint=model,prompt=prompt.strip(),negative=negative.strip(),aspect=aspect,width=w,height=h,steps=steps,seed=seed,status='queued',stage='Waiting for render engine',progress=0,created=time.time())

def image_graph(job):
    def node(name,**inputs):return {'class_type':name,'inputs':inputs}
    return {
        '1':node('CheckpointLoaderSimple',ckpt_name=job['checkpoint']),
        '5':node('CLIPTextEncode',text=job['prompt'],clip=['1',1]),
        '6':node('CLIPTextEncode',text=job['negative'],clip=['1',1]),
        '8':node('EmptyLatentImage',width=job['width'],height=job['height'],batch_size=1),
        '9':node('KSampler',model=['1',0],positive=['5',0],negative=['6',0],latent_image=['8',0],seed=job['seed'],steps=job['steps'],cfg=7.0,sampler_name='euler',scheduler='normal',denoise=1.0),
        '11':node('VAEDecode',samples=['9',0],vae=['1',2]),
        '12':node('SaveImage',images=['11',0],filename_prefix='ugn/'+job['id']+'/image')
    }
