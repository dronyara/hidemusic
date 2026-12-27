package app.hidemusic.scrobbler;
import android.content.*;
import android.app.*;
import android.media.MediaMetadata;
import android.media.session.*;
import android.os.*;
import android.service.notification.NotificationListenerService;
import java.util.concurrent.*;

final class Trace {
    static SharedPreferences file;
    static volatile int rev;
    static int track;
    static synchronized void init(Context c){
        if(file==null){
            file=c.getSharedPreferences("trace",Context.MODE_PRIVATE);
            log("Процесс плеера 3.0 · Android "+Build.VERSION.SDK_INT);
        }
    }
    static synchronized String read(){return file==null?"":file.getString("events","");}
    static synchronized void clear(){if(file!=null)file.edit().clear().apply();rev++;}
    static synchronized void log(String msg){
        if(file==null)return;
        String t=new java.text.SimpleDateFormat("HH:mm:ss",java.util.Locale.ROOT).format(new java.util.Date());
        String value=t+"  "+msg+"\n"+read();
        int at=-1;
        for(int i=0;i<160;i++){at=value.indexOf('\n',at+1);if(at<0)break;}
        file.edit().putString("events",at<0?value:value.substring(0,at+1)).apply();
        rev++;
    }
}
final class Background {
    static long start=-1,last,gap;
    static int sent,polls,changes;
    static String report="";
    static synchronized void hide(long t){
        if(start>=0)return;
        start=last=t;
        gap=sent=polls=changes=0;
    }
    static synchronized void poll(long t){
        if(start<0 || t<last)return;
        gap=Math.max(gap,t-last);
        last=t;
        polls++;
    }
    static synchronized void accepted(long queued){
        if(start>=0 && queued>=start)sent++;
    }
    static synchronized void changed(){if(start>=0)changes++;}
    static synchronized String resume(long t){
        if(start<0)return "";
        long duration=t-start;
        start=-1;
        if(duration<10000)return "";
        gap=Math.max(gap,t-last);
        report=String.format(java.util.Locale.ROOT,
            "В фоне %d с · опросов %d · максимальный перерыв %.1f с · новых треков %d · подтверждений HideMusic %d",
            duration/1000,polls,gap/1000.0,changes,sent);
        return report;
    }
    static synchronized String read(){return report;}
    static synchronized void clear(){report="";}
}

public class Player extends NotificationListenerService {
    static volatile boolean monitoring;
    static volatile Player listener;
    volatile long lastPoll;
    long lastUptime, lastError, renewAt, rejectedStamp=-1;
    PowerManager power;
    PowerManager.WakeLock playbackLock;
    void keepPolling(boolean playing){
        if(!playing || !monitoring || power.isInteractive()){
            if(playbackLock!=null && playbackLock.isHeld())playbackLock.release();
            renewAt=0;
            return;
        }
        if(playbackLock==null){
            playbackLock=power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"HideMusic:Playback");
            playbackLock.setReferenceCounted(false);
        }
        long now=SystemClock.elapsedRealtime();
        if(now>=renewAt || !playbackLock.isHeld()){
            playbackLock.acquire(20000L);
            renewAt=now+10000L;
        }
    }
    static long sleepMillis(long elapsed,long uptime){
        return Math.max(0,elapsed-uptime);
    }
    void checkGap(){
        long wall=SystemClock.elapsedRealtime(),up=SystemClock.uptimeMillis();
        Background.poll(wall);
        long gap=wall-lastPoll;
        if(lastPoll!=0 && gap>3000){
            Trace.log("Опрос: разрыв "+gap+" мс · сон "+sleepMillis(gap,up-lastUptime)+" мс · экран "+
                (power.isInteractive()?"вкл":"выкл")+" · Doze "+power.isDeviceIdleMode());
        }
        lastPoll=wall;lastUptime=up;
    }
    static volatile long retryLive;

    public static class Monitor extends Service {
        final Handler handler=new Handler(Looper.getMainLooper());
        @Override public IBinder onBind(Intent intent){return null;}
        long checked,lastReport;
        final Runnable ensure=new Runnable(){
            @Override public void run(){
                if(!getSharedPreferences("prefs",MODE_PRIVATE).getBoolean("enabled",false)){
                    stopSelf();return;
                }
                long now=SystemClock.elapsedRealtime();
                Player current=listener;
                if(checked!=0 && now-checked>8500)
                    Trace.log("Служба: разрыв "+(now-checked)+" мс");
                checked=now;
                if(now-lastReport>=30000){
                    lastReport=now;
                    ActivityManager.RunningAppProcessInfo info=new ActivityManager.RunningAppProcessInfo();
                    ActivityManager.getMyMemoryState(info);
                    String limit=Build.VERSION.SDK_INT>=28 && getSystemService(ActivityManager.class).isBackgroundRestricted()?"да":"нет";
                    Trace.log("Служба · приоритет "+info.importance+" · ограничение "+limit+" · опрос "+
                        (current==null?"выключен":Math.max(0,now-current.lastPoll)+" мс назад"));
                }
                if(connected && current!=null && SystemClock.elapsedRealtime()-current.lastPoll>4500){
                    Trace.log("Задержка опроса · перезапуск");
                    current.refresh();
                }
                if(!connected){
                    ComponentName listener=new ComponentName(Monitor.this,Player.class);
                    try{
                        if(getSystemService(NotificationManager.class).isNotificationListenerAccessGranted(listener))
                            {Trace.log("Переподключение к плееру");NotificationListenerService.requestRebind(listener);}
                    }catch(RuntimeException ignored){}
                }
                handler.postDelayed(this,5000);
            }
        };
        @Override public int onStartCommand(Intent intent,int flags,int startId){
            Trace.init(this);if(!monitoring)Trace.log("Фоновая служба запущена");monitoring=true;
            String channel="scrobbling";
            getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel(channel,"Скробблер",NotificationManager.IMPORTANCE_LOW));
            PendingIntent main=PendingIntent.getActivity(this,0,new Intent(this,Main.class),
                PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
            startForeground(25,new Notification.Builder(this,channel)
                .setSmallIcon(android.R.drawable.ic_media_play).setContentTitle("HideMusic")
                .setContentText("Скробблер работает в фоне").setContentIntent(main)
                .setOngoing(true).setOnlyAlertOnce(true).build());
            if(checked==0){handler.removeCallbacks(ensure);handler.post(ensure);}
            return START_STICKY;
        }
        @Override public void onDestroy(){monitoring=false;Trace.log("Служба остановлена");handler.removeCallbacks(ensure);super.onDestroy();}
    }

    final MediaSessionManager.OnActiveSessionsChangedListener changed=sessions->refresh();
    static volatile String current="",by="",hm="",lb="",fm="";
    static volatile long elapsed=-1,length=0;
    static volatile boolean connected;
    final HandlerThread worker=new HandlerThread("HideMusicSessions");
    Handler timer;
    @Override public void onCreate(){
        super.onCreate();
        worker.start();
        timer=new Handler(worker.getLooper());
        power=getSystemService(PowerManager.class);
    }
    static volatile android.graphics.Bitmap artwork;
    long retry;
    MediaSessionManager manager;
    ComponentName component;
    String selected="";
    MediaController currentController;
    final MediaController.Callback callback=new MediaController.Callback(){
        @Override public void onPlaybackStateChanged(PlaybackState s){refresh();}
        @Override public void onMetadataChanged(MediaMetadata m){refresh();}
        @Override public void onSessionDestroyed(){refresh();}
    };
    void refresh(){
        if(listener!=this)return;
        timer.removeCallbacks(poll);
        timer.post(poll);
    }
    void follow(MediaController c){
        if(currentController!=null && c!=null &&
           currentController.getSessionToken().equals(c.getSessionToken()))return;
        if(currentController!=null)currentController.unregisterCallback(callback);
        currentController=c;
        if(c!=null)c.registerCallback(callback,timer);
    }
    SharedPreferences prefs;
    boolean active,done;
    long sent,prev,started,heard,lastPos=-1,revision;
    String key="";
    @Override public void onListenerConnected(){
        Trace.init(this);Trace.log("Доступ к плееру подключён");
        prefs=getSharedPreferences("prefs",MODE_PRIVATE);
        manager=getSystemService(MediaSessionManager.class);
        component=new ComponentName(this,Player.class);
        listener=this;connected=true;
        try{
            manager.removeOnActiveSessionsChangedListener(changed);
            manager.addOnActiveSessionsChangedListener(changed,component,timer);
        }catch(RuntimeException ignored){}
        if(!prefs.contains("device"))prefs.edit().putString("device","android-"+java.util.UUID.randomUUID()).apply();
        refresh();
    }
    @Override public void onListenerDisconnected(){
        if(listener!=this)return;
        listener=null;Trace.log("Слушатель отключён");connected=false;
        if(manager!=null)try{manager.removeOnActiveSessionsChangedListener(changed);}catch(RuntimeException ignored){}
        timer.removeCallbacks(poll);
        timer.post(()->{
            if(listener==this)return;
            keepPolling(false);
            follow(null);
            if(listener==null)pause();
        });
    }
    @Override public void onDestroy(){
        onListenerDisconnected();

        worker.quitSafely();
        super.onDestroy();
    }
    void pause(){
        keepPolling(false);
        if(active){
            Trace.log("Пауза · нет активной сессии");active=false;
            current=by="";
            elapsed=-1;
            artwork=null;
            Net.send(prefs,"paused","","","",0,-1,0,"",null,null);
        }
    }
    final Runnable poll=new Runnable(){
        public void run(){
            try{
                if(listener!=Player.this)return;
                checkGap();
                if(prefs.getBoolean("enabled",false)){
                    if(SystemClock.elapsedRealtime()>=retry){
                        Net.flush(prefs);
                        retry=SystemClock.elapsedRealtime()+20000;
                    }
                    String filter=prefs.getString("filter","");
                    java.util.List<MediaController> sessions=manager.getActiveSessions(component);
                    Sources.remember(prefs,sessions);
                    for(MediaController c:sessions){
                        if(!Sources.allows(filter,c.getPackageName()))continue;
                        PlaybackState state=c.getPlaybackState();
                        MediaMetadata m=c.getMetadata();
                        if(m!=null && state!=null && state.getState()==PlaybackState.STATE_PLAYING && sample(c,m,state))return;
                    }
                }
                follow(null);
                pause();
            }catch(RuntimeException e){
                keepPolling(false);
                if(lastPoll-lastError>8000){Trace.log("Опрос: "+e.getClass().getSimpleName());lastError=lastPoll;}
                Player.hm="Проверь доступ к плееру";}
            finally{timer.removeCallbacks(this);if(listener==Player.this)timer.postDelayed(this,1000);}
        }
    };
    String service="", artUri="";
    boolean sample(MediaController c, MediaMetadata m, PlaybackState s){
        String title=m.getString(MediaMetadata.METADATA_KEY_TITLE);
        if(title==null || title.isEmpty())title=m.getString(MediaMetadata.METADATA_KEY_DISPLAY_TITLE);
        if(title==null || title.isEmpty())return false;
        follow(c);
        keepPolling(true);
        String pkg=c.getPackageName();
        service=pkg.startsWith("com.soundcloud.")?"SoundCloud":
                (pkg.startsWith("com.vkontakte.")||pkg.startsWith("com.vk."))?"VK":"";
        if(service.equals("VK")){
            String clean=title.replaceFirst("(?iu)^(?:\\[E\\]|🅴|Ⓔ)\\s*|\\s+(?:\\[E\\]|\\(E\\)|🅴|Ⓔ|E)$","").trim();
            if(!clean.isEmpty())title=clean;
        }
        artUri=m.getString(MediaMetadata.METADATA_KEY_ALBUM_ART_URI);
        if(artUri==null)artUri=m.getString(MediaMetadata.METADATA_KEY_ART_URI);
        boolean missingArt=artwork==null;
        artwork=m.getBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART);
        if(artwork==null)artwork=m.getBitmap(MediaMetadata.METADATA_KEY_ART);
        if(artwork==null)artwork=m.getBitmap(MediaMetadata.METADATA_KEY_DISPLAY_ICON);
        String artist=m.getString(MediaMetadata.METADATA_KEY_ARTIST);
        if(artist==null)artist=m.getString(MediaMetadata.METADATA_KEY_ALBUM_ARTIST);
        if(artist==null || artist.isEmpty())artist=m.getString(MediaMetadata.METADATA_KEY_DISPLAY_SUBTITLE);
        if((artist==null || artist.isEmpty()) && title.contains(" - ")){
            String[] parts=title.split(" - ",2);
            artist=parts[0]; title=parts[1];
        }
        String album=m.getString(MediaMetadata.METADATA_KEY_ALBUM);
        long now=SystemClock.elapsedRealtime(),duration=m.getLong(MediaMetadata.METADATA_KEY_DURATION);
        long pos=s.getPosition();
        if(pos>=0 && s.getLastPositionUpdateTime()>0)
            pos+=Math.round(Math.max(0,now-s.getLastPositionUpdateTime())*s.getPlaybackSpeed());
        if(duration>0)pos=Math.min(pos,duration);
        String next=c.getPackageName()+"\n"+artist+"\n"+title;
        long dt=now-prev;
        boolean seek=pos>=0 && lastPos>=0 && Math.abs(pos-lastPos-dt)>1800;
        long rev=prefs.getLong("revision",0);
        boolean fresh=!next.equals(key) || (!active && dt>300000) || (seek && duration>0 && lastPos>=duration-4000 && pos<3000);
        if(fresh && !next.equals(key) && !key.isEmpty() && s.getLastPositionUpdateTime()>0 &&
            s.getLastPositionUpdateTime()<prev && now-s.getLastPositionUpdateTime()>2000){
            Trace.log("Смена трека · ждём новую позицию");
            rejectedStamp=s.getLastPositionUpdateTime();
        }
        if(rejectedStamp==s.getLastPositionUpdateTime())pos=-1;else rejectedStamp=-1;
        if(fresh){
            Background.changed();
            Trace.track++;
            Trace.log("Трек #"+Trace.track+" · "+(service.isEmpty()?"другой плеер":service)+" · "+duration/1000+" с");
            started=System.currentTimeMillis()/1000;
            heard=0;
            done=false;
        }else if(active)heard+=Math.min(dt,30000);
        by=artist==null?"":artist;
        current=title;
        length=duration;
        elapsed=pos;
        if(fresh || !active || (lastPos<0 && pos>=0) || dt>3000 || seek || (missingArt && artwork!=null) || now-sent>=8000 || (retryLive>0 && now>=retryLive) || revision!=rev){
            retryLive=0;
            Trace.log("#"+Trace.track+" · позиция "+pos+" мс · исходная "+s.getPosition()+" · обложка "+(artwork!=null?"да":"нет"));
            deliver(fresh || !active || revision!=rev?"playing_now":"sync",title,by,album,duration,pos,started);
            sent=now;
        }
        if(!done && (duration<=0 || duration>30000) && heard>=(duration>0?Math.min(duration/2,240000):60000)){
            deliver("single",title,by,album,duration,pos,started);
            done=true;
        }
        active=true;
        revision=rev;
        lastPos=pos;
        prev=now;
        key=next;
        return true;
    }
    void deliver(String kind,String title,String artist,String album,long duration,long pos,long start){
        Net.send(prefs,kind,title,artist,album,duration,pos,start,service,artUri,artwork);
    }
}
