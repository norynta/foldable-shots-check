#!/bin/bash
# Builds one small demo app. $1 = name, $2 = targetSdk, $3 = locked|open, $4 = id|noid (does the text field have an id?)
set -euo pipefail
B=$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1); P="$ANDROID_HOME/platforms/android-36/android.jar"
rm -rf w; mkdir -p w/src/demo w/out; X=""; I=""
[ "$3" = locked ] && X='android:screenOrientation="portrait" android:resizeableActivity="false"'
[ "$4" = id ] && I='e.setId(1001);'
cat > w/AndroidManifest.xml <<M
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.norynta.demo.$1" android:versionCode="1">
<uses-sdk android:minSdkVersion="26" android:targetSdkVersion="$2"/>
<application android:label="Trail notes" android:theme="@android:style/Theme.Material.Light.NoActionBar"><activity android:name="demo.Main" android:exported="true" $X><intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter></activity></application></manifest>
M
cat > w/src/demo/Main.java <<J
package demo;
import android.app.Activity; import android.graphics.*; import android.graphics.drawable.*; import android.os.Bundle; import android.view.*; import android.widget.*;
public class Main extends Activity {
  int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }
  TextView text(String s, int sp, int color, boolean bold) { TextView t = new TextView(this); t.setText(s); t.setTextSize(sp); t.setTextColor(color); if (bold) t.setTypeface(Typeface.DEFAULT_BOLD); return t; }
  GradientDrawable box(int color) { GradientDrawable g = new GradientDrawable(); g.setColor(color); g.setCornerRadius(dp(16)); return g; }
  @Override protected void onCreate(Bundle b) {
    super.onCreate(b);
    LinearLayout l = new LinearLayout(this); l.setOrientation(LinearLayout.VERTICAL); l.setPadding(dp(20), dp(52), dp(20), dp(20)); l.setBackgroundColor(0xffeaf3ec);
    l.addView(text("Trail notes", 30, 0xff12402b, true));
    EditText e = new EditText(this); $I e.setHint("Add a note"); e.setTextColor(0xff12402b); l.addView(e);
    String[][] rows = {{"Ridge loop", "8.4 km, 420 m up"}, {"Lake path", "3.1 km, flat"}, {"Old quarry", "5.7 km, 180 m up"}, {"Pine valley", "11.2 km, 610 m up"}};
    int[] c = {0xff2e7d52, 0xff2b6c99, 0xffa65f1c, 0xff6a4fa3};
    int cols = getResources().getConfiguration().screenWidthDp >= 600 ? 2 : 1; LinearLayout line = null;
    for (int i = 0; i < rows.length; i++) {
      if (i % cols == 0) { line = new LinearLayout(this); l.addView(line, new LinearLayout.LayoutParams(-1, -2)); }
      LinearLayout card = new LinearLayout(this); card.setOrientation(LinearLayout.VERTICAL); card.setPadding(dp(18), dp(18), dp(18), dp(18)); card.setBackground(box(c[i]));
      card.addView(text(rows[i][0], 20, Color.WHITE, true)); card.addView(text(rows[i][1], 15, 0xffffffff, false));
      LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, -2, 1); p.setMargins(dp(4), dp(6), dp(4), dp(6)); line.addView(card, p);
    }
    setContentView(l);
  }
}
J
"$B/aapt2" link -o w/a.apk -I "$P" --manifest w/AndroidManifest.xml
javac -source 11 -target 11 -cp "$P" -d w/out w/src/demo/Main.java 2> /dev/null
"$B/d8" --lib "$P" --output w w/out/demo/*.class
(cd w && zip -q a.apk classes.dex)
"$B/zipalign" -f 4 w/a.apk "$1.apk"
[ -f test.jks ] || keytool -genkeypair -keystore test.jks -storepass android -keypass android -alias t -dname CN=test -keyalg RSA -validity 30 2> /dev/null
"$B/apksigner" sign --ks test.jks --ks-pass pass:android "$1.apk"
