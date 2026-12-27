package app.hidemusic.scrobbler;
import android.app.*;
import android.content.*;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.*;
import android.provider.Settings;
import android.text.InputType;
import android.view.*;
import android.widget.*;
import java.util.Locale;

public class Main extends Activity {
    LinearLayout logs;
    TextView logView,health,battery,summary;
    String lastBackground="";
    void openBattery(boolean app){
        Intent intent=app?new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,Uri.parse("package:"+getPackageName())):
            new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS);
        try{startActivity(intent);}
        catch(RuntimeException missing){
            if(!app)openBattery(true);else toast("Открой настройки HideMusic вручную");
        }
    }
    void batteryStatus(){
        PowerManager pm=getSystemService(PowerManager.class);
        boolean exempt=pm.isIgnoringBatteryOptimizations(getPackageName());
        battery.setText(exempt?"Android · HideMusic в исключениях батареи":"Android · HideMusic вне исключений батареи");
        summary.setText(lastBackground.isEmpty()?"Для проверки включи музыку и сверни приложение на минуту.":lastBackground);
    }
    int seen=-1;
    int amber,dark,panel,muted,ink,theme,tab;
    final String[] themes={"Эфир","Журнал","Студия"};
    LinearLayout recent,services,home,history,settings,rows,hero;
    ScrollView viewport;
    ImageView cover;
    Bitmap previous;
    TextView hm,brain,last;
    Button[] tabs=new Button[4];
    String lastHistory="";
    Bitmap vinyl(){
        Bitmap img=Bitmap.createBitmap(480,480,Bitmap.Config.ARGB_8888);
        Canvas c=new Canvas(img);
        c.drawColor(0xff38383e);
        Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
        for(int r=225;r>55;r-=3){
            p.setColor(r%2==0?0xff141619:0xff2a2d32);
            c.drawCircle(240,240,r,p);
        }
        p.setColor(amber);c.drawCircle(240,240,64,p);
        p.setColor(dark);c.drawCircle(240,240,13,p);
        return img;
    }
    void page(int index){
        tab=index;
        if(index==3)showLogs();
        logs.setVisibility(index==3?View.VISIBLE:View.GONE);
        for(int i=0;i<4;i++){
            tabs[i].setTextColor(i==index?amber:muted);
            tabs[i].setTypeface(i==index?Typeface.DEFAULT_BOLD:Typeface.DEFAULT);
            tabs[i].setSelected(i==index);
        }
        home.setVisibility(index==0?View.VISIBLE:View.GONE);
        history.setVisibility(index==1?View.VISIBLE:View.GONE);
        settings.setVisibility(index==2?View.VISIBLE:View.GONE);
        viewport.scrollTo(0,0);
    }
    LinearLayout group(LinearLayout parent){
        LinearLayout l=new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        add(parent,l);
        return l;
    }
    TextView service(String name){
        LinearLayout row=new LinearLayout(this);
        if(theme==2)row.setOnClickListener(v->page(2));
        row.setMinimumHeight(dp(48));
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(16),dp(12),dp(16),dp(12));
        services.addView(row,new LinearLayout.LayoutParams(-1,-2));
        TextView t=new TextView(this);
        t.setText(name);
        t.setTextSize(15);
        t.setTextColor(ink);
        t.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
        row.addView(t);
        TextView info=new TextView(this);
        info.setGravity(Gravity.END);
        info.setPadding(dp(8),0,0,0);
        info.setTextColor(muted);
        row.addView(info,new LinearLayout.LayoutParams(0,-2,1));
        return info;
    }
    void delivery(TextView t,String state,boolean configured){
        String s=!configured?"Не подключён":!prefs.getBoolean("enabled",false)?"Остановлено":
            state.isEmpty()?"Ожидание":state.endsWith("✓")?"Доставлено":state;
        t.setText(s);
        t.setTextColor(s.equals("Доставлено")?amber:muted);
    }
    void logRows(){
        String raw=historyData;
        if(raw.equals(lastHistory))return;
        lastHistory=raw;
        rows.removeAllViews();
        recent.removeAllViews();
        try{
            org.json.JSONArray list=new org.json.JSONArray(raw);
            if(list.length()==0)text(rows,"Здесь появятся треки, отправленные с телефона.",15,muted);
            for(int i=list.length()-1;i>=Math.max(0,list.length()-30);i--){
                org.json.JSONObject row=list.getJSONObject(i);
                org.json.JSONObject song=new org.json.JSONObject(row.getString("body")).getJSONArray("payload")
                    .getJSONObject(0).getJSONObject("track_metadata");
                if(i>=list.length()-5){
                    LinearLayout preview=group(recent);
                    preview.setPadding(0,dp(8),0,0);
                    TextView name=text(preview,song.getString("track_name"),16,ink);
                    name.setTypeface(Typeface.DEFAULT_BOLD);
                    String at=new java.text.SimpleDateFormat("HH:mm",Locale.US)
                        .format(new java.util.Date(row.getLong("at")*1000));
                    text(preview,song.optString("artist_name")+"  ·  "+at+
                         (row.optBoolean("sent")?"":"  ·  В очереди"),13,muted);
                    preview.setOnClickListener(v->page(1));
                }
                LinearLayout item=group(rows);
                item.setBackground(rounded(panel));
                item.setPadding(dp(16),dp(12),dp(16),dp(4));
                text(item,song.getString("track_name"),17,ink);
                text(item,song.optString("artist_name"),14,muted);
                boolean sent=row.optBoolean("sent");
                String date=new java.text.SimpleDateFormat("dd.MM   HH:mm",Locale.US)
                    .format(new java.util.Date(row.getLong("at")*1000));
                text(item,date+(sent?"   ·   Сохранено":"   ·   В очереди"),13,sent?muted:amber);
            }
        }catch(Exception e){text(rows,"Не удалось открыть журнал",14,muted);}
    }
    RemotePrefs prefs;
    int coverId;
    String journal="",historyData="[]";
    boolean visible,querying;
    final java.util.concurrent.ExecutorService ipc=java.util.concurrent.Executors.newSingleThreadExecutor();
    void signal(String method,String arg){
        ipc.execute(()->{try{prefs.call(method,arg,null);}catch(RuntimeException ignored){}});
    }
    LinearLayout body;
    TextView title,by,status,time;
    ProgressBar bar;
    EditText link,lb;
    Button auth,stop;
    Handler timer=new Handler(Looper.getMainLooper());
    int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    GradientDrawable rounded(int color){
        GradientDrawable g=new GradientDrawable();
        g.setColor(color);
        g.setCornerRadius(dp(10));
        return g;
    }
    void add(LinearLayout parent,View view){
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);
        lp.bottomMargin=dp(8);
        parent.addView(view,lp);
    }
    TextView text(LinearLayout parent,String caption,int size,int color){
        TextView v=new TextView(this);
        v.setText(caption);
        v.setTextSize(size);
        v.setTextColor(color);
        if(size>=20)v.setTypeface(Typeface.DEFAULT_BOLD);
        add(parent,v);
        return v;
    }
    Button button(String name,boolean primary,View.OnClickListener action){
        Button b=new Button(this);
        b.setText(name);
        b.setAllCaps(false);
        b.setTextColor(primary?dark:ink);
        b.setBackground(rounded(primary?amber:panel));
        b.setOnClickListener(action);
        add(body,b);
        return b;
    }
    EditText input(LinearLayout parent,String hint,String value){
        EditText e=new EditText(this);
        e.setSingleLine(true);
        e.setHint(hint);
        e.setTextColor(ink);
        e.setHintTextColor(muted);
        e.setText(value);
        e.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        e.setTextSize(15);
        e.setBackground(rounded(panel));
        e.setPadding(dp(16),dp(12),dp(16),dp(12));
        add(parent,e);
        return e;
    }
    void toast(String message){Toast.makeText(this,message,Toast.LENGTH_LONG).show();}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        prefs=new RemotePrefs(this);
        render(prefs.getBoolean("enabled",false)?0:2);
    }
    void render(int selected){
        String draftLink=link==null?prefs.getString("link",""):link.getText().toString();
        String draftToken=lb==null?prefs.getString("lb",""):lb.getText().toString();
        theme=prefs.getInt("theme",0);
        if(theme<0||theme>=themes.length)theme=0;
        previous=null;
        lastHistory="";
        boolean light=theme==1;
        dark=light?0xfff1eee5:theme==2?0xff101917:0xff0d0e10;
        panel=light?0xffe7e2d6:theme==2?0xff192823:0xff191a1d;
        muted=light?0xff615e56:theme==2?0xffacc3bc:0xffb9bac6;
        amber=light?0xff9d311c:theme==2?0xffb4edaf:0xffff7771;
        ink=light?0xff24251e:0xfffafafa;
        getWindow().getDecorView().setSystemUiVisibility(light?
            View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR:0);
        ScrollView scroll=new ScrollView(this);
        scroll.setBackgroundColor(dark);
        scroll.setOnApplyWindowInsetsListener((v,i)->{
            v.setPadding(0,i.getSystemWindowInsetTop(),0,i.getSystemWindowInsetBottom());
            return i;
        });
        body=new LinearLayout(this);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(20),dp(24),dp(20),dp(24));
        scroll.addView(body);
        setContentView(scroll);
        viewport=scroll;
        LinearLayout header=new LinearLayout(this);
        header.setGravity(Gravity.CENTER_VERTICAL);
        add(body,header);
        TextView brand=new TextView(this);
        brand.setText("HideMusic");
        brand.setTextSize(23);
        brand.setTextColor(ink);
        brand.setTypeface(Typeface.DEFAULT_BOLD);
        header.addView(brand,new LinearLayout.LayoutParams(0,-2,1));
        TextView version=new TextView(this);
        version.setText("3.0");
        version.setTextColor(muted);
        header.addView(version);
        LinearLayout nav=new LinearLayout(this);
        add(body,nav);
        String[] names={"Плеер","История","Настройки","Логи"};
        for(int i=0;i<4;i++){
            final int item=i;
            Button b=tabs[i]=new Button(this);
            b.setAllCaps(false);
            b.setPadding(0,0,0,0);
            b.setMinimumWidth(0);b.setMinWidth(0);
            b.setText(names[i]);b.setTextSize(13);
            b.setSingleLine(true);
            b.setAutoSizeTextTypeUniformWithConfiguration(9,13,1,android.util.TypedValue.COMPLEX_UNIT_SP);
            b.setBackgroundColor(Color.TRANSPARENT);
            b.setOnClickListener(v->page(item));
            nav.addView(b,new LinearLayout.LayoutParams(0,dp(46),new float[]{1,1.2f,1.55f,.85f}[i]));
        }
        LinearLayout shell=body;
        home=group(shell);
        history=group(shell);
        settings=group(shell);
        logs=group(shell);
        text(logs,"Журнал скробблера",21,ink);
        health=text(logs,"",14,muted);
        summary=text(logs,"",15,ink);
        battery=text(logs,"",13,muted);
        Button bg=new Button(this);
        bg.setText("Фоновая работа");
        bg.setAllCaps(false);bg.setTextColor(amber);bg.setBackground(rounded(panel));
        bg.setOnClickListener(v->{
            boolean tecno=(Build.BRAND+" "+Build.MANUFACTURER).toLowerCase(Locale.ROOT).contains("tecno");
            String help="Проверь именно HideMusic. В настройках батареи разреши работу в фоне. В списке оптимизации выбери все приложения и найди HideMusic.";
            if(tecno)help+="\n\nНа TECNO проверь также Phone Master → Инструменты → Управление автозапуском. Разреши HideMusic. В Battery Lab проверь ограничения для HideMusic. Названия зависят от версии HiOS.";
            new AlertDialog.Builder(this).setTitle("Работа в фоне").setMessage(help)
                .setPositiveButton("О приложении",(dialog,which)->openBattery(true))
                .setNeutralButton("Оптимизация",(dialog,which)->openBattery(false))
                .setNegativeButton("Закрыть",null).show();
        });
        add(logs,bg);
        batteryStatus();
        LinearLayout actions=new LinearLayout(this);
        add(logs,actions);
        for(String action:new String[]{"Копировать","Очистить"}){
            Button b=new Button(this);
            b.setText(action);b.setAllCaps(false);b.setTextSize(14);
            b.setBackground(rounded(panel));b.setTextColor(ink);
            b.setOnClickListener(v->{
                if(action.equals("Очистить")){
                    new AlertDialog.Builder(this).setMessage("Очистить журнал?").setNegativeButton("Отмена",null)
                        .setPositiveButton("Очистить",(dialog,which)->{prefs.call("clear",null,null);journal="";lastBackground="";showLogs();}).show();
                }else{
                    getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("HideMusic",
                        "HideMusic 3.0 · Android "+Build.VERSION.SDK_INT+"\n"+journal));
                    toast("Журнал скопирован");
                }
            });
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,dp(46),1);
            if(actions.getChildCount()==0)lp.rightMargin=dp(8);
            actions.addView(b,lp);
        }
        text(logs,"Последние 160 событий. Новые сверху. Во время воспроизведения с выключенным экраном HideMusic удерживает процессор активным.",13,muted);
        logView=text(logs,"",13,ink);
        logView.setTypeface(Typeface.MONOSPACE);
        logView.setTextIsSelectable(true);
        logView.setLineSpacing(dp(3),1f);
        seen=-1;
        text(history,"История HideMusic",22,ink);
        Button erase=new Button(this);
        erase.setText("Очистить историю");erase.setAllCaps(false);erase.setTextColor(amber);
        erase.setBackground(rounded(panel));add(history,erase);
        erase.setOnClickListener(v->new AlertDialog.Builder(this).setTitle("Очистить историю на телефоне?")
            .setMessage("Треки исчезнут с главной и из истории этого аккаунта. Очередь отправки и записи в сервисах сохранятся.")
            .setNegativeButton("Отмена",null).setPositiveButton("Очистить",(dialog,which)->{
                if(prefs.call("clearHistory",null,null).getBoolean("ok")){
                    historyData="[]";
                    lastHistory="";logRows();toast("История очищена");
                }else toast("Не удалось очистить историю");
            }).show());
        rows=group(history);
        hero=group(home);
        LinearLayout details;
        cover=new ImageView(this);
        cover.setScaleType(ImageView.ScaleType.CENTER_CROP);
        cover.setBackground(rounded(panel));
        cover.setClipToOutline(true);
        cover.setImageBitmap(vinyl());
        if(theme==0){
            FrameLayout sleeve=new FrameLayout(this);
            sleeve.setBackground(rounded(panel));
            sleeve.setClipToOutline(true);
            int side=Math.max(dp(220),Math.min(dp(370),getResources().getDisplayMetrics().widthPixels-dp(40)));
            LinearLayout.LayoutParams frame=new LinearLayout.LayoutParams(-1,side);
            hero.addView(sleeve,frame);
            sleeve.addView(cover,new FrameLayout.LayoutParams(-1,-1));
            details=new LinearLayout(this);
            details.setOrientation(LinearLayout.VERTICAL);
            details.setPadding(dp(18),dp(68),dp(18),dp(12));
            details.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{0x00080b17,0xe6080b17,0xff080b17}));
            sleeve.addView(details,new FrameLayout.LayoutParams(-1,-2,Gravity.BOTTOM));
        }else{
            LinearLayout strip=new LinearLayout(this);
            strip.setGravity(Gravity.CENTER_VERTICAL);
            add(hero,strip);
            int side=dp(light?104:80);
            strip.addView(cover,new LinearLayout.LayoutParams(side,side));
            details=new LinearLayout(this);
            details.setOrientation(LinearLayout.VERTICAL);
            details.setPadding(dp(16),dp(8),0,0);
            strip.addView(details,new LinearLayout.LayoutParams(0,-2,1));
        }
        title=text(details,"Включи музыку",theme==0?26:21,ink);
        title.setMaxLines(2);
        title.setEllipsize(android.text.TextUtils.TruncateAt.END);
        if(light)title.setTypeface(Typeface.SERIF);
        by=text(details,"",15,theme==0?0xffd5dae5:muted);
        by.setMaxLines(1);
        by.setEllipsize(android.text.TextUtils.TruncateAt.END);
        bar=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        bar.setProgressTintList(android.content.res.ColorStateList.valueOf(amber));
        bar.setMax(1000);
        bar.setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(panel));
        add(hero,bar);
        time=text(hero,"Ожидание",13,amber);
        time.setGravity(Gravity.CENTER);
        time.setFontFeatureSettings("tnum");
        services=group(theme==2?home:settings);
        services.setBackground(rounded(panel));
        hm=service("HideMusic");brain=service("ListenBrainz");last=service("Last.fm");
        body=home;
        status=text(body,"",14,muted);
        status.setGravity(Gravity.CENTER);
        stop=button("Остановить",true,v->{
            if(prefs.getBoolean("enabled",false)){
                prefs.edit().putBoolean("enabled",false).apply();
                stopService(new Intent(this,Player.Monitor.class));
            }
            else page(2);
        });
        Button all=button("История",false,v->page(1));
        all.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);
        all.setTextSize(19);
        all.setBackgroundColor(Color.TRANSPARENT);
        recent=group(home);
        if(theme!=2)settings.removeView(services);
        body=settings;
        text(body,"Настройки",24,ink);
        text(body,"Оформление",16,muted);
        LinearLayout selector=new LinearLayout(this);
        add(body,selector);
        for(int i=0;i<themes.length;i++){
            int id=i;
            Button option=new Button(this);
            option.setAllCaps(false);
            option.setText(themes[i]);
            option.setTextSize(14);
            option.setPadding(0,0,0,0);
            option.setTextColor(theme==i?dark:ink);
            option.setBackground(rounded(theme==i?ink:panel));
            option.setSelected(theme==i);
            option.setOnClickListener(v->{
                if(id==theme)return;
                prefs.edit().putInt("theme",id).apply();
                render(2);
                timer.removeCallbacks(tick);
                timer.post(tick);
            });
            LinearLayout.LayoutParams slot=new LinearLayout.LayoutParams(0,dp(46),1);
            slot.setMargins(dp(2),0,dp(2),0);
            selector.addView(option,slot);
        }
        text(body,"Источники музыки",17,ink).setPadding(0,dp(12),0,0);
        Button sources=button(Sources.label(prefs.getString("filter","")),false,null);
        sources.setOnClickListener(v->Sources.choose(this,prefs.getString("filter",""),new java.util.HashSet<>(prefs.call("players",null,null).getStringArrayList("ids")),rule->{
            prefs.edit().putString("filter",rule).apply();
            sources.setText(Sources.label(rule));
        }));
        text(body,"Подключения",20,ink).setPadding(0,dp(14),0,dp(4));
        if(theme!=2)add(body,services);
        text(body,"HideMusic",17,ink);
        link=input(body,"Личная ссылка из «Карточек»",draftLink);
        text(body,"ListenBrainz · по желанию",15,muted);
        lb=input(body,"Личный токен",draftToken);
        auth=button("Подключить Last.fm",false,v->authorize());
        text(body,"Для доступа к плееру нужен системный доступ к уведомлениям. Приложение использует медиасессии и не читает текст сообщений.",14,muted);
        button("Доступ к плееру",false,v->startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)));
        button("Сохранить и запустить",true,v->{
            String url=link.getText().toString().trim(),token=lb.getText().toString().trim();
            if(!url.isEmpty()&&!url.matches("https://[a-zA-Z0-9.:-]+/np/[a-zA-Z0-9_-]+/?")){
                toast("Проверь ссылку HideMusic");return;
            }
            if(url.isEmpty()&&token.isEmpty()&&!prefs.contains("session")){
                toast("Подключи хотя бы один сервис");return;
            }
            Player.hm=Player.lb=Player.fm="";
            prefs.edit().putString("link",url).putString("lb",token).putBoolean("enabled",true)
                .putLong("revision",System.currentTimeMillis()).apply();
            page(0);
            monitor();
            if(Build.VERSION.SDK_INT>=33 && checkSelfPermission("android.permission.POST_NOTIFICATIONS")!=0)
                requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"},31);
            toast(Player.connected?"Скробблер включён":"Разреши доступ к плееру");
        });
        page(selected);
    }
    @Override public void onBackPressed(){
        if(tab!=0)page(0);else super.onBackPressed();
    }
    void authorize(){
        if(prefs.contains("session")){
            prefs.edit().remove("api").remove("secret").remove("session").remove("account").apply();
            Player.fm="";
            return;
        }
        if(prefs.contains("pending")){
            exchange(prefs.getString("api",""),prefs.getString("secret",""),prefs.getString("pending",""));
            return;
        }
        LinearLayout box=new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(20),dp(16),dp(20),0);
        EditText api=input(box,"API key",""),secret=input(box,"Shared secret","");
        new AlertDialog.Builder(this,theme==1?AlertDialog.THEME_DEVICE_DEFAULT_LIGHT:AlertDialog.THEME_DEVICE_DEFAULT_DARK).setTitle("Last.fm").setView(box)
            .setNeutralButton("Получить ключи",(d,w)->open("https://www.last.fm/api/account/create"))
            .setPositiveButton("Войти",(d,w)->exchange(api.getText().toString().trim(),secret.getText().toString().trim(),null))
            .setNegativeButton("Отмена",null).show();
    }
    void open(String url){startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(url)));}
    void exchange(String key,String secret,String token){
        auth.setEnabled(false);
        new Thread(()->{
            try{
                if(token==null){
                    String t=Net.last(key,secret,"auth.getToken").getString("token");
                    prefs.edit().putString("pending",t).putString("api",key).putString("secret",secret).apply();
                    runOnUiThread(()->open("https://www.last.fm/api/auth/?api_key="+Uri.encode(key)+"&token="+Uri.encode(t)));
                }else{
                    org.json.JSONObject s=Net.last(key,secret,"auth.getSession","token",token).getJSONObject("session");
                    prefs.edit().remove("pending").putString("session",s.getString("key"))
                         .putString("account",s.getString("name")).putLong("revision",System.currentTimeMillis()).apply();
                }
            }catch(Exception e){
                prefs.edit().remove("pending").apply();
                runOnUiThread(()->toast("Проверь подключение, ключи и разрешение Last.fm"));
            }finally{runOnUiThread(()->auth.setEnabled(true));}
        }).start();
    }
    String stamp(long ms){return String.format(Locale.US,"%d:%02d",ms/60000,ms/1000%60);}
    final Runnable tick=new Runnable(){
        public void run(){
            if(!visible || querying)return;
            querying=true;
            Bundle req=new Bundle();
            req.putInt("coverId",coverId);
            req.putBoolean("music",tab<2);
            req.putBoolean("logs",tab==3);
            ipc.execute(()->{
                try{
                    Bundle b=prefs.call("snapshot",null,req);
                    runOnUiThread(()->{
                        if(!visible)return;
                        Player.connected=b.getBoolean("connected");
                        Player.monitoring=b.getBoolean("monitoring");
                        Player.current=b.getString("title","");
                        Player.by=b.getString("artist","");
                        Player.length=b.getLong("length");
                        Player.elapsed=b.getLong("elapsed");
                        Player.hm=b.getString("hm","");
                        Player.fm=b.getString("fm","");
                        Player.lb=b.getString("lb","");
                        if(b.containsKey("events")){journal=b.getString("events","");lastBackground=b.getString("summary","");}
                        if(b.containsKey("history")){
                            historyData=b.getString("history","[]");
                            if(coverId!=b.getInt("coverId")){
                                coverId=b.getInt("coverId");
                                Player.artwork=b.getParcelable("cover");
                            }
                        }
                        displayState();
                    });
                }catch(RuntimeException ex){
                    runOnUiThread(()->health.setText("Нет связи с фоновой службой"));
                }finally{
                    timer.post(()->{querying=false;if(visible)timer.postDelayed(tick,800);});
                }
            });
        }
    };
    void displayState(){
            boolean on=prefs.getBoolean("enabled",false);
            stop.setText(on?"Остановить":"Подключить сервисы");
            status.setText(!on?"Скробблер остановлен":!Player.connected?"Нужен доступ к плееру":"Скробблер включён");
            delivery(hm,Player.hm,!prefs.getString("link","").isEmpty());
            delivery(brain,Player.lb,!prefs.getString("lb","").isEmpty());
            delivery(last,Player.fm,prefs.contains("session"));
            if(tab==3)showLogs();
            logRows();
            Bitmap b=Player.artwork;
            if(previous!=b){
                previous=b;
                if(b==null || b.isRecycled())b=vinyl();
                cover.setImageBitmap(b);
            }
            auth.setText(prefs.contains("session")?"Отключить Last.fm · "+prefs.getString("account",""):
                    prefs.contains("pending")?"Я подтвердил вход в Last.fm":"Подключить Last.fm");
            title.setText(Player.current.isEmpty()?"Включи музыку":Player.current);
            by.setText(Player.by);
            by.setVisibility(android.text.TextUtils.isEmpty(Player.by)?View.GONE:View.VISIBLE);
            time.setText(Player.current.isEmpty()?"Ожидание":Player.elapsed<0?"Играет":
                stamp(Player.elapsed)+"    /    "+(Player.length>0?stamp(Player.length):"—:—"));
            bar.setProgress(Player.length>0?(int)(Player.elapsed*1000/Player.length):0);
    }
    void showLogs(){
        batteryStatus();
        health.setText((Player.connected?"Плеер подключён":"Нет связи с плеером")+" · "+
            (Player.monitoring?"Служба работает":"Служба остановлена"));
        {
            String value=journal;
            String display=value.isEmpty()?"Пока нет событий":value;
            if(!display.contentEquals(logView.getText()))logView.setText(display);
        }
    }
    void monitor(){
        if(prefs.getBoolean("enabled",false)){
            try{startForegroundService(new Intent(this,Player.Monitor.class));}
            catch(RuntimeException denied){signal("error",null);toast("Не удалось запустить фоновую службу");}
        }
    }
    @Override protected void onResume(){super.onResume();visible=true;signal("screen","open");monitor();timer.post(tick);}
    @Override protected void onDestroy(){ipc.shutdown();super.onDestroy();}
    @Override protected void onPause(){visible=false;signal("screen","closed");timer.removeCallbacks(tick);super.onPause();}
}
