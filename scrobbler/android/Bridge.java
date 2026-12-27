package app.hidemusic.scrobbler;

import android.content.*;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.*;
import java.util.Objects;

/** App-private bridge. The playback process alone owns the preferences and journal. */
public final class Bridge extends ContentProvider {
    static final Uri URI=Uri.parse("content://app.hidemusic.scrobbler.state");
    SharedPreferences prefs;
    Bitmap previous,small;
    String lastHistory,history;
    @Override public boolean onCreate(){
        Context c=getContext();
        prefs=c.getSharedPreferences("prefs",Context.MODE_PRIVATE);
        Trace.init(c);
        return true;
    }
    private synchronized void cover(Bundle result,int known){
        Bitmap b=Player.artwork;
        if(b!=previous){
            previous=b;small=null;
            if(b!=null && !b.isRecycled()){
                try{
                    double scale=Math.min(1,240.0/Math.max(b.getWidth(),b.getHeight()));
                    small=Bitmap.createScaledBitmap(b,Math.max(1,(int)(b.getWidth()*scale)),
                        Math.max(1,(int)(b.getHeight()*scale)),true);
                }catch(RuntimeException ignored){}
            }
        }
        int id=System.identityHashCode(small);
        result.putInt("coverId",id);
        if(known!=id)result.putParcelable("cover",small);
    }
    private synchronized String history(){
        String raw=prefs.getString("plays."+Net.owner(prefs.getString("link","")),"[]");
        if(!raw.equals(lastHistory)){
            lastHistory=raw;
            history="[]";
            try{
                org.json.JSONArray list=new org.json.JSONArray(Sources.visible(raw)),out=new org.json.JSONArray();
                for(int i=Math.max(0,list.length()-30);i<list.length();i++)out.put(list.get(i));
                String value=out.toString();
                if(value.length()<90000)history=value;
            }catch(Exception ignored){}
        }
        return history;
    }
    @Override public Bundle call(String method,String arg,Bundle fields){
        if(Binder.getCallingUid()!=android.os.Process.myUid())throw new SecurityException();
        Bundle out=new Bundle();
        if("players".equals(method)){
            out.putStringArrayList("ids",new java.util.ArrayList<>(prefs.getStringSet("seenPlayers",java.util.Collections.emptySet())));
        }else if("clearHistory".equals(method)){
            out.putBoolean("ok",Sources.clear(prefs));
        }else if("edit".equals(method)){
            SharedPreferences.Editor e=prefs.edit();
            for(String k:fields.keySet()){
                Object v=fields.get(k);
                if(v==null)e.remove(k);
                else if(v instanceof String)e.putString(k,(String)v);
                else if(v instanceof Integer)e.putInt(k,(Integer)v);
                else if(v instanceof Long)e.putLong(k,(Long)v);
                else if(v instanceof Boolean)e.putBoolean(k,(Boolean)v);
            }
            e.apply();
            if(fields.containsKey("revision") || fields.containsKey("enabled") || fields.containsKey("filter")){
                Player.hm=Player.lb=Player.fm="";
                Player p=Player.listener;
                if(p!=null)p.refresh();
            }
        }else if("config".equals(method)){
            for(String k:new String[]{"filter","link","lb","session","pending","account","api","secret"})
                if(prefs.contains(k))out.putString(k,prefs.getString(k,""));
            out.putBoolean("enabled",prefs.getBoolean("enabled",false));
            out.putInt("theme",prefs.getInt("theme",0));
        }else if("clear".equals(method)){Trace.clear();Background.clear();}
        else if("screen".equals(method)){
            long now=SystemClock.elapsedRealtime();
            if("open".equals(arg)){
                String summary=Background.resume(now);
                if(!summary.isEmpty())Trace.log(summary);
                android.os.PowerManager pm=getContext().getSystemService(android.os.PowerManager.class);
                Trace.log("Экран открыт · исключение батареи HideMusic "+
                    (pm.isIgnoringBatteryOptimizations(getContext().getPackageName())?"да":"нет")+
                    " · экономия "+(pm.isPowerSaveMode()?"вкл":"выкл"));
            }else{
                if(prefs.getBoolean("enabled",false))Background.hide(now);
                Trace.log("Экран скрыт");
            }
        }
        else if("error".equals(method))Trace.log("Не удалось запустить службу");
        else if("snapshot".equals(method)){
            out.putBoolean("connected",Player.connected);
            out.putBoolean("monitoring",Player.monitoring);
            out.putString("title",Player.current);out.putString("artist",Player.by);
            out.putLong("length",Player.length);out.putLong("elapsed",Player.elapsed);
            out.putString("hm",Player.hm);out.putString("lb",Player.lb);out.putString("fm",Player.fm);
            if(fields.getBoolean("logs")){
                out.putString("events",Trace.read());
                out.putString("summary",Background.read());
            }
            if(fields.getBoolean("music")){
                out.putString("history",history());
                cover(out,fields.getInt("coverId"));
            }
        }
        return out;
    }
    @Override public Cursor query(Uri u,String[] p,String w,String[] a,String o){return null;}
    @Override public String getType(Uri u){return null;}
    @Override public Uri insert(Uri u,ContentValues v){return null;}
    @Override public int delete(Uri u,String s,String[] a){return 0;}
    @Override public int update(Uri u,ContentValues v,String s,String[] a){return 0;}
}

final class RemotePrefs {
    final ContentResolver resolver;
    volatile Bundle local;
    RemotePrefs(Context c){
        resolver=c.getContentResolver();
        local=call("config",null,null);
    }
    Bundle call(String method,String arg,Bundle fields){
        return Objects.requireNonNull(resolver.call(Bridge.URI,method,arg,fields));
    }
    String getString(String k,String d){return local.getString(k,d);}
    boolean getBoolean(String k,boolean d){return local.getBoolean(k,d);}
    int getInt(String k,int d){return local.getInt(k,d);}
    boolean contains(String k){return local.containsKey(k);}
    Edit edit(){return new Edit();}
    final class Edit {
        final Bundle updates=new Bundle();
        Edit putBoolean(String k,boolean b){updates.putBoolean(k,b);return this;}
        Edit putString(String k,String s){updates.putString(k,s);return this;}
        Edit putLong(String k,long n){updates.putLong(k,n);return this;}
        Edit putInt(String k,int n){updates.putInt(k,n);return this;}
        Edit remove(String k){updates.putString(k,null);return this;}
        void apply(){
            synchronized(RemotePrefs.this){
                call("edit",null,updates);
                local=call("config",null,null);
            }
        }
    }
}
