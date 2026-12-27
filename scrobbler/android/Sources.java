package app.hidemusic.scrobbler;
import android.app.*;
import android.content.*;
import android.content.pm.*;
import android.media.session.*;
import android.widget.*;import android.media.session.MediaController;
import java.util.*;
import org.json.*;

final class Sources {
    static final String[] modes={"Все приложения","Только выбранные","Кроме выбранных"};
    static int mode(String value){return value.startsWith("only:")?1:value.startsWith("except:")?2:value.isEmpty()?0:1;}
    static Set<String> selected(String value){
        Set<String> ids=new HashSet<>(Arrays.asList(value.substring(value.indexOf(':')+1).split(",")));
        ids.remove("");
        return ids;
    }
    static boolean allows(String rule,String name){
        if(rule.isEmpty())return true;
        return selected(rule).contains(name)==(mode(rule)==1);
    }
    static String label(String rule){
        int m=mode(rule);
        return modes[m]+(m==0?"":" · "+selected(rule).size());
    }
    static void remember(SharedPreferences prefs,List<MediaController> sessions){
        Set<String> known=prefs.getStringSet("seenPlayers",Collections.emptySet());
        Set<String> added=new HashSet<>(known);
        for(MediaController c:sessions)added.add(c.getPackageName());
        if(!added.equals(known))prefs.edit().putStringSet("seenPlayers",added).apply();
    }
    static void choose(Main a,String rule,Set<String> known,java.util.function.Consumer<String> save){
        Set<String> checked=selected(rule);
        Set<String> ids=new HashSet<>(known);
        ids.addAll(checked);
        PackageManager pm=a.getPackageManager();
        try{
            for(MediaController c:a.getSystemService(MediaSessionManager.class).getActiveSessions(new ComponentName(a,Player.class)))
                ids.add(c.getPackageName());
        }catch(SecurityException ignored){}
        for(ResolveInfo r:pm.queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_APP_MUSIC),0))
            ids.add(r.activityInfo.packageName);
        for(ResolveInfo r:pm.queryIntentActivities(new Intent(Intent.ACTION_VIEW).setType("audio/*"),0))
            ids.add(r.activityInfo.packageName);
        Map<String,String> labels=new HashMap<>();
        for(String id:ids){
            try{labels.put(id,pm.getApplicationLabel(pm.getApplicationInfo(id,0)).toString());}
            catch(PackageManager.NameNotFoundException e){labels.put(id,id);}
        }
        List<String> sorted=new ArrayList<>(ids);
        sorted.sort(Comparator.comparing(labels::get,String.CASE_INSENSITIVE_ORDER));
        LinearLayout wrap=new LinearLayout(a);
        wrap.setPadding(a.dp(18),0,a.dp(18),0);
        wrap.setOrientation(LinearLayout.VERTICAL);
        RadioGroup group=new RadioGroup(a);
        wrap.addView(group);
        LinearLayout list=new LinearLayout(a);
        list.setOrientation(LinearLayout.VERTICAL);
        for(int i=0;i<modes.length;i++){
            RadioButton radio=new RadioButton(a);radio.setId(101+i);radio.setText(modes[i]);group.addView(radio);
        }
        TextView tip=new TextView(a);
        tip.setText("Нет приложения? Включи в нём трек и открой список заново.");
        tip.setPadding(0,a.dp(8),0,a.dp(10));list.addView(tip);
        for(String id:sorted){
            CheckBox row=new CheckBox(a);
            String name=labels.get(id);
            row.setText(Collections.frequency(labels.values(),name)>1?name+" · "+id:name);
            row.setChecked(checked.contains(id));
            row.setOnCheckedChangeListener((b,on)->{if(on)checked.add(id);else checked.remove(id);});
            list.addView(row);
        }
        group.setOnCheckedChangeListener((g,id)->list.setVisibility(id==101?8:0));
        group.check(101+mode(rule));
        wrap.addView(list);
        ScrollView scroll=new ScrollView(a);scroll.addView(wrap);
        AlertDialog dlg=new AlertDialog.Builder(a).setTitle("Источники музыки").setView(scroll)
            .setNegativeButton("Отмена",null).setPositiveButton("Применить",null).create();
        dlg.show();
        dlg.getButton(-1).setOnClickListener(v->{
            int m=group.getCheckedRadioButtonId()-101;
            if(m==1 && checked.isEmpty()){a.toast("Выбери хотя бы одно приложение");return;}
            save.accept(m==0 || checked.isEmpty()?"":(m==1?"only:":"except:")+String.join(",",checked));
            dlg.dismiss();
        });
    }
    static String visible(String raw){
        try{
            JSONArray src=new JSONArray(raw),out=new JSONArray();
            for(int i=0;i<src.length();i++)if(!src.getJSONObject(i).optBoolean("hidden"))out.put(src.get(i));
            return out.toString();
        }catch(JSONException bad){return "[]";}
    }
    static boolean clear(SharedPreferences prefs){
        synchronized(Net.class){
            String key="plays."+Net.owner(prefs.getString("link",""));
            try{
                JSONArray src=new JSONArray(prefs.getString(key,"[]")),pending=new JSONArray();
                for(int i=0;i<src.length();i++){
                    JSONObject row=src.getJSONObject(i);
                    if(!row.optBoolean("sent"))pending.put(row.put("hidden",true));
                }
                prefs.edit().putString(key,pending.toString()).apply();
                return true;
            }catch(JSONException bad){return false;}
        }
    }
}
