BRANDS={key:{'name':name,'site':'https://example.org/'+key,'community':'https://example.org/community','tags':'#Gaming','starter':'An original gaming community.','prompt':…3496 tokens truncated…               m.manage_watch({'id':w['id'],'action':'pause'});m.monitor_tick(due+3700);self.assertEqual(fetch.call_count,2)
                m.manage_watch({'id':w['id'],'action':'resume'})
            with patch('publishers.bluesky_stats',side_effect=ValueError('unavailable')) as bad:
                upcoming=m.snapshot()['watches'][0]['next_at'];m.monitor_tick(upcoming);m.monitor_tick(upcoming+1);bad.assert_called_once()
            self.assertTrue(m.snapshot()['watches'][0]['last_error'])
            m.manage_watch({'id':w['id'],'action':'remove'});self.assertEqual(m.snapshot()['watches'],[])
    def test_youtube_watch_requires_remembered_key(self):
        with tempfile.TemporaryDirectory() as root:
            m=Marketing(root)
            with self.assertRaises(ValueError):m.add_watch({'platform':'youtube','id':'abcdefghijk','hours':1})
    def test_actual_montage(self):
        ffmpeg=shutil.which('ffmpeg')
        if not ffmpeg:
            try:import imageio_ffmpeg;ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
            except ImportError:self.skipTest('FFmpeg unavailable')
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);s=Studio(root,root/'comfy',False);m=SocialManager(s,False)
            try:
                ids=[];originals=[]
                for i,(color,dim) in enumerate([('purple','96x64'),('cyan','64x96')]):
                    src=root/f'input{i}.mp4'
                    subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-y','-f','lavfi','-i',f'color=c={color}:s={dim}:r=8','-t','0.5','-c:v','libx264','-pix_fmt','yuv420p',str(src)],check=True)
                    raw=src.read_bytes();ids.append(m.import_video(src.name,io.BytesIO(raw),len(raw)));originals.append(raw)
                m.assets[0]['synthetic']=True
                with self.assertRaises(ValueError):m.montage({'assets':ids[:1],'aspect':'wide','title':'Promo'})
                out=m.montage({'assets':ids,'aspect':'wide','title':'Promo'})
                dest=m.asset_path(out);self.assertTrue(dest.is_file());self.assertTrue(m.assets[-1]['synthetic'])
                self.assertEqual(m.assets[-1]['type'],'Assembled promo')
                self.assertEqual([m.asset_path(a).read_bytes() for a in ids],originals)
                subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-i',str(dest),'-f','null','-'],check=True)
                ffprobe=shutil.which('ffprobe')
                if ffprobe:
                    info=json.loads(subprocess.check_output([ffprobe,'-v','error','-show_streams','-show_format','-of','json',str(dest)]))
                    self.assertEqual(len(info['streams']),1);self.assertEqual(info['streams'][0]['width'],1280)
                    self.assertAlmostEqual(float(info['format']['duration']),1,delta=.15)
            finally:s.stop=True;s.wake.set();s.worker.join(3)
