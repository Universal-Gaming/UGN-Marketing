"""Pinned public model files and local workflow definitions."""
from pathlib import Path
BASE = 'https://huggingface.co/Comfy-Org/Wan-2.1/resolve/main/split_files/'
FILES = {
    'encoder': ('text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors','c3355d30191f1f066b26d93fba017ae9809dce6c627dda5f6a66eaa651204f68'),
    'vae': ('vae/wan_2.1_vae.safetensors','2fc39d31359a4b0a64f55876d8ff7fa8d780956ae2cb13463b0223e15148976b'),
    't2v': ('diffusion_models/wan2.1_t2v_1.3B_fp16.safetensors','be531024cd9018cb5b48c40cfbb6a6191645b1c792eb8bf4f8c1c6e10f924dc5'),
    'vace': ('diffusion_models/wan2.1_vace_1.3B_fp16.safetensors','640ccc0577e6a5d4bb15cd91b11b699ef914fc55f126c5a1c544e152130784f2'),
}
MODELS = {'t2v': {'name':'Wan 2.1 · Text to video','files':['encoder','vae','t2v']}, 'vace': {'name':'Wan 2.1 VACE · Reference video','files':['encoder','vae','vace']}}
PRESETS = {
    'draft': {'label':'Draft', 'dimensions': {'wide':(384,224),'vertical':(224,384),'square':(320,320)}, 'frames':17,'steps':20},
    'balanced': {'label':'Balanced', 'dimensions': {'wide':(512,288),'vertical':(288,512),'square':(384,384)},'frames':33,'steps':25},
    '480p': {'label':'480p · Higher memory', 'dimensions': {'wide':(832,480),'vertical':(480,832),'square':(480,480)},'frames':33,'steps':30},
}
FPS=16

def model_ready(root, model):
    return all((Path(root)/'models'/FILES[k][0]).is_file() and (Path(root)/'models'/FILES[k][0]).stat().st_size>100_000_000 for k in MODELS[model]['files'])

def graph(j):
    """Own API graph based on documented ComfyUI core nodes; no custom/API nodes."""
    p={}
    def add(i, klass, **inputs):
        p[str(i)]={'class_type':klass,'inputs':inputs}
        return [str(i),0]
    vae=add(1,'VAELoader',vae_name=Path(FILES['vae'][0]).name)
    clip=add(2,'CLIPLoader',clip_name=Path(FILES['encoder'][0]).name,type='wan',device='cpu')
    model=add(3,'UNETLoader',unet_name=Path(FILES[j['model']][0]).name,weight_dtype='default')
    model=add(4,'ModelSamplingSD3',model=model,shift=8.0)
    pos=add(5,'CLIPTextEncode',clip=clip,text=j['prompt'])
    neg=add(6,'CLIPTextEncode',clip=clip,text=j['negative'])
    shape=dict(width=j['width'],height=j['height'],length=j['frames'],batch_size=1)
    if j['model']=='vace':
        img=add(7,'LoadImage',image=j['reference'])
        add(8,'WanVaceToVideo',positive=pos,negative=neg,vae=vae,reference_image=img,strength=1.0,**shape)
        pos,neg,latent=['8',0],['8',1],['8',2]
    else:
        latent=add(8,'EmptyHunyuanLatentVideo',**shape)
    sampled=add(9,'KSampler',model=model,positive=pos,negative=neg,latent_image=latent,seed=j['seed'],steps=j['steps'],cfg=6.0,sampler_name='uni_pc',scheduler='simple',denoise=1.0)
    if j['model']=='vace':
        sampled=add(10,'TrimVideoLatent',samples=sampled,trim_amount=['8',3])
    frames=add(11,'VAEDecodeTiled',samples=sampled,vae=vae,tile_size=256,overlap=32,temporal_size=16,temporal_overlap=4)
    add(12,'SaveImage',images=frames,filename_prefix=f"ugn/{j['id']}/frame")
    return p
