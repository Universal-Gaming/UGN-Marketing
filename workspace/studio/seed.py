"""Start with a blank personal workspace and editable, original starter layouts."""
from sqlalchemy import select
from . import render
from .models import Design, Workspace

VOICE = dict(full_name="", tone="Friendly and clear", description="", audience="", cta="", emoji="",
             website="", discord="", prohibited=[], preferred=[], required_tags=[], disclaimers=[])

def templates():
    for name, cat, w, h, headline, subtitle in [
        ("Community announcement", "Announcements", 1080, 1080, "BIG NEWS", "Share your update here"),
        ("Event invitation", "Events", 1080, 1350, "YOU'RE INVITED", "Date · Time · Location"),
        ("Story cover", "Vertical", 1080, 1920, "WHAT'S NEW?", "Add your message"),
        ("Video thumbnail", "Video", 1280, 720, "YOUR HEADLINE", "Watch now"),
        ("Landscape banner", "Banners", 1920, 1080, "YOUR COMMUNITY", "Make it yours"),
        ("Product spotlight", "Promotions", 1080, 1080, "DISCOVER MORE", "Introduce your project"),
    ]:
        u=min(w,h)
        def text(t,y,size,color):return dict(type="text", name=t, text=t,x=w*.09,y=y,w=w*.82,h=size*1.3,
              size=size,font="sora800",color=color,align="left",lh=1.12)
        layers=[dict(type="rect",name="Accent",x=w*.09,y=h*.16,w=w*.17,h=u*.027,colors=["#52d6df","#9c7cff"],radius=6),
                text(headline,h*.25,u*.087,"#f3f5ff"),text(subtitle,h*.52,u*.043,"#b7c4de"),
                dict(type="rect",name="Footer",x=w*.09,y=h*.78,w=w*.82,h=u*.006,colors=["#52d6df"])]
        yield name,cat,w,h,dict(bg=dict(colors=["#10182e","#24204c"],angle=110),layers=layers)

def run(s):
    if s.scalar(select(Workspace.id).limit(1)):
        return False
    s.add(Workspace(slug="community",name="My community",kind="network",color="#8b78e8",voice=VOICE.copy()))
    s.flush()
    for name,cat,w,h,doc in templates():
        s.add(Design(name=name,category=cat,is_template=True,width=w,height=h,doc=render.clean(doc,w,h)))
    return True
