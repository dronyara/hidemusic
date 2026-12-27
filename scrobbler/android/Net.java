package app.hidemusic.scrobbler;
import java.io.*;
import java.net.*;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicBoolean;
import org.json.*;
import android.content.SharedPreferences;

final class Net {
    static final java.util.concurrent.atomic.AtomicLong sequence=new java.util.concurrent.atomic.AtomicLong();
    static JSONObject post(String url, String token, String body) throws Exception {
        HttpURLConnection c=(HttpURLConnection)new URL(url).openConnection();
        c.setConnectTimeout(6000);
        c.setReadTimeout(7000);
        c.setInstanceFollowRedirects(false);
        c.setDoOutput(true);
        c.setRequestMethod("POST");
        c.setRequestProperty("User-Agent","HideMusicAndroid/1.0");
        c.setRequestProperty("Content-Type",token==null?"application/x-www-form-urlencoded":"application/json");
        if(token!=null)c.setRequestProperty("Authorization","Token "+token);
        try {
            try(OutputStream out=c.getOutputStream()){out.write(body.getBytes("UTF-8"));}
            int code=c.getResponseCode();
            if(url.endsWith("/lb/1/submit-listens"))Trace.log("HideMusic · HTTP "+code);
            if(code/100!=2)throw new IOException();
            try(BufferedReader r=new BufferedReader(new InputStreamReader(c.getInputStream(),"UTF-8"))){
                StringBuilder b=new StringBuilder();
                String line;
                while((line=r.readLine())!=null)b.append(line);
                return b.length()==0?new JSONObject():new JSONObject(b.toString());
            }
        }finally{c.disconnect();}
    }
    static JSONObject last(String api,String secret,String method,String... args)throws Exception{
        TreeMap<String,String> p=new TreeMap<>();
        p.put("api_key",api);
        p.put("method",method);
        for(int i=0;i<args.length;i+=2)p.put(args[i],args[i+1]);
        StringBuilder raw=new StringBuilder(),body=new StringBuilder("format=json");
        for(String k:p.keySet()){
            raw.append(k).append(p.get(k));
            body.append("&").append(k).append("=").append(URLEncoder.encode(p.get(k),"UTF-8"));
        }
        byte[] sig=MessageDigest.getInstance("MD5").digest(raw.append(secret).toString().getBytes("UTF-8"));
        body.append("&api_sig=");
        for(byte v:sig)body.append(String.format(Locale.US,"%02x",v&255));
        JSONObject res=post("https://ws.audioscrobbler.com/2.0/",null,body.toString());
        if(res.has("error") || (res.has("scrobbles") && res.getJSONObject("scrobbles").getJSONObject("@attr").optInt("ignored")>0))
            throw new IOException();
        return res;
    }
    static final ExecutorService live=Executors.newSingleThreadExecutor();
    static final ExecutorService archive=Executors.newSingleThreadExecutor();
    static final ExecutorService brainz=Executors.newSingleThreadExecutor();
    static final ExecutorService lastFm=Executors.newSingleThreadExecutor();
    static final AtomicBoolean flushing=new AtomicBoolean();

    static String owner(String link){
        try {
            return android.util.Base64.encodeToString(MessageDigest.getInstance("SHA-256")
                .digest(link.getBytes("UTF-8")),android.util.Base64.NO_WRAP);
        } catch(Exception e){throw new IllegalStateException(e);}
    }

    static synchronized void remember(SharedPreferences prefs,String link,String payload,long at){
        try{
            String key="plays."+owner(link);
            JSONArray rows=new JSONArray(prefs.getString(key,"[]"));
            for(int i=rows.length()-1;i>=0;i--){
                JSONObject row=rows.getJSONObject(i);
                if(row.getLong("at")==at)return;
                if(row.getLong("at")<System.currentTimeMillis()/1000-29*86400 ||
                   (rows.length()>=40 && row.optBoolean("sent")))rows.remove(i);
            }
            rows.put(new JSONObject().put("at",at).put("body",payload));
            prefs.edit().putString(key,rows.toString()).apply();
        }catch(Exception e){Player.hm="Ошибка записи истории";}
    }

    static void flush(SharedPreferences prefs){
        String link=prefs.getString("link","");
        if(link.isEmpty() || !flushing.compareAndSet(false,true))return;
        archive.submit(()->{
            String key="plays."+owner(link);
            try{
                JSONArray rows=new JSONArray(prefs.getString(key,"[]"));
                for(int i=0;i<rows.length();i++){
                    JSONObject row=rows.getJSONObject(i);
                    if(row.optBoolean("sent") || !prefs.getBoolean("enabled",false) ||
                       !link.equals(prefs.getString("link","")))continue;
                    if(row.getLong("at")<System.currentTimeMillis()/1000-29*86400)continue;
                    String[] parts=link.split("/np/");
                    post(parts[0]+"/lb/1/submit-listens",parts[1],row.getString("body"));
                    synchronized(Net.class){
                        JSONArray actual=new JSONArray(prefs.getString(key,"[]"));
                        for(int j=0;j<actual.length();j++)
                            if(actual.getJSONObject(j).getLong("at")==row.getLong("at"))
                                {
                                    if(actual.getJSONObject(j).optBoolean("hidden"))actual.remove(j);
                                    else actual.getJSONObject(j).put("sent",true);
                                    break;
                                }
                        prefs.edit().putString(key,actual.toString()).apply();
                    }
                }
            }catch(Exception e){Player.hm="История в очереди";}
            finally{flushing.set(false);}
        });
    }

    static volatile String ack="", lastTrack="", lastDigest="";
    static String attachArt(JSONObject data,android.graphics.Bitmap art,String link){
        if(art==null || art.isRecycled())return "";
        try{
            int w=art.getWidth(),h=art.getHeight();
            double ratio=Math.min(1.0,512.0/Math.max(w,h));
            android.graphics.Bitmap small=android.graphics.Bitmap.createScaledBitmap(art,
                Math.max(1,(int)(w*ratio)),Math.max(1,(int)(h*ratio)),true);
            ByteArrayOutputStream out=new ByteArrayOutputStream();
            if(!small.compress(android.graphics.Bitmap.CompressFormat.JPEG,83,out) || out.size()>240000)return "";
            byte[] raw=out.toByteArray();
            StringBuilder id=new StringBuilder();
            for(byte b:MessageDigest.getInstance("SHA-256").digest(raw))
                id.append(String.format(Locale.US,"%02x",b&255));
            String digest=id.toString();
            data.put("artId",digest);
            if(!ack.equals(owner(link)+digest))
                data.put("artJpeg",android.util.Base64.encodeToString(raw,android.util.Base64.NO_WRAP));
            return digest;
        }catch(Exception e){return "";}
    }

    static void send(SharedPreferences prefs,String kind,String title,String artist,String album,
                     long duration,long pos,long start,String service,String artUri,android.graphics.Bitmap art){
        String link=prefs.getString("link",""),lb=prefs.getString("lb",""),sk=prefs.getString("session","");
        boolean sync=kind.equals("sync"),paused=kind.equals("paused"),single=kind.equals("single");
        String payload;
        try{
            JSONObject extra=new JSONObject().put("duration_ms",duration).put("submission_client","HideMusic Android");
            if(pos>=0)extra.put("position",pos/1000.0);
            JSONObject meta=new JSONObject().put("track_name",title).put("artist_name",artist)
                .put("release_name",album).put("additional_info",extra);
            JSONObject listen=new JSONObject().put("track_metadata",meta);
            if(single)listen.put("listened_at",start);
            payload=new JSONObject().put("listen_type",sync?"playing_now":kind)
                .put("payload",paused?new JSONArray():new JSONArray().put(listen)).toString();
        }catch(Exception e){return;}
        String identity=owner(link)+"|"+title+"|"+artist+"|"+album+"|"+duration;
        if(!link.isEmpty() && single){
            String record=payload;
            try{
                if(identity.equals(lastTrack) && !lastDigest.isEmpty())
                    record=new JSONObject(payload).put("artId",lastDigest).toString();
            }catch(Exception ignored){}
            remember(prefs,link,record,start);
            flush(prefs);
        }else if(!link.isEmpty()){
            long queued=android.os.SystemClock.elapsedRealtime();
            long request=sequence.incrementAndGet();
            int number=Trace.track;
            live.submit(()->{
            try{
                if(sequence.get()!=request || !link.equals(prefs.getString("link","")))return;
                if(!paused && android.os.SystemClock.elapsedRealtime()-queued>5000){
                    Trace.log("Запрос устарел · повтор");Player.retryLive=android.os.SystemClock.elapsedRealtime();return;
                }
                Trace.log("#"+number+" · "+kind+" → HideMusic");
                JSONObject liveData=new JSONObject(payload).put("device",prefs.getString("device","")).put("service",service);
                if(service.equals("SoundCloud") && artUri!=null && artUri.startsWith("https://i1.sndcdn.com/"))
                    liveData.put("cover",artUri);
                String digest=paused?"":attachArt(liveData,art,link);
                if(sequence.get()!=request)return;
                long ready=android.os.SystemClock.elapsedRealtime();
                if(!paused && ready-queued>5000){
                    Trace.log("Задержка подготовки · повтор");Player.retryLive=ready;return;
                }
                if(!paused && pos>=0){
                    JSONObject extra=liveData.getJSONArray("payload").getJSONObject(0)
                        .getJSONObject("track_metadata").getJSONObject("additional_info");
                    long adjusted=pos+(ready-queued);
                    extra.put("position",(duration>0?Math.min(duration,adjusted):adjusted)/1000.0);
                }
                String tagged=liveData.toString();
                String[] parts=link.split("/np/");
                long started=android.os.SystemClock.elapsedRealtime();
                JSONObject result=post(parts[0]+"/lb/1/submit-listens",parts[1],tagged);
                if(!paused)Background.accepted(queued);
                long took=android.os.SystemClock.elapsedRealtime()-started;
                if(took>2000 && !paused && sequence.get()==request)Player.retryLive=android.os.SystemClock.elapsedRealtime();
                if(!digest.isEmpty()){
                    boolean ok=result.optBoolean("artSaved");
                    ack=ok?owner(link)+digest:"";
                    lastDigest=ok?digest:"";
                    lastTrack=identity;
                }
                Trace.log("#"+number+" · очередь и подготовка "+(started-queued)+" мс · сеть "+took+" мс");
                Player.hm="HideMusic ✓";
            }catch(Exception ex){
                Trace.log("#"+number+" · ошибка "+ex.getClass().getSimpleName());
                if(!paused && sequence.get()==request)Player.retryLive=android.os.SystemClock.elapsedRealtime()+2500;
                Player.hm="Нет связи или неверная ссылка";}
            });
        }
        if(paused || sync)return;
        if(!lb.isEmpty())brainz.submit(()->{
            try{post("https://api.listenbrainz.org/1/submit-listens",lb,payload); Player.lb="ListenBrainz ✓";}
            catch(Exception e){Player.lb="Ошибка ListenBrainz";}
        });
        String key=prefs.getString("api",""),secret=prefs.getString("secret","");
        if(!sk.isEmpty())lastFm.submit(()->{
            try{

                if(single)last(key,secret,"track.scrobble","sk",sk,"artist",artist,"track",title,"timestamp",""+start);
                else last(key,secret,"track.updateNowPlaying","sk",sk,"artist",artist,"track",title);
                Player.fm="Last.fm ✓";
            }catch(Exception ex){Player.fm="Ошибка Last.fm";}
        });
    }
}
