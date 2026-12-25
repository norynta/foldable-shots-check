#!/bin/bash
# Builds a tiny app with one deliberate fault. $1 = locked (portrait only, fixed size) or forgets (typed text is lost).
set -euo pipefail
B=$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1); P=$(ls -d "$ANDROID_HOME"/platforms/android-3* | sort -V | tail -1)/android.jar
mkdir -p w/src/bad w/out; X=""
[ "$1" = locked ] && X='android:screenOrientation="portrait" android:resizeableActivity="false"'
cat > w/AndroidManifest.xml <<M
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.norynta.bad$1" android:versionCode="1">
<uses-sdk android:minSdkVersion="26" android:targetSdkVersion="34"/>
<application android:label="Bad" android:theme="@android:style/Theme.Material.Light.NoActionBar"><activity android:name="bad.Main" android:exported="true" $X><intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter></activity></application></manifest>
M
cat > w/src/bad/Main.java <<'J'
package bad;
import android.app.Activity; import android.os.Bundle; import android.widget.*;
public class Main extends Activity {
  @Override protected void onCreate(Bundle b) {
    super.onCreate(b);
    LinearLayout l = new LinearLayout(this); l.setOrientation(LinearLayout.VERTICAL); l.setPadding(60, 200, 60, 60); l.setBackgroundColor(0xffffe0b2);
    TextView t = new TextView(this); t.setText("Your name"); t.setTextSize(28); l.addView(t);
    EditText e = new EditText(this); e.setHint("Type here"); l.addView(e); // no id, so Android cannot restore the text
    setContentView(l);
  }
}
J
"$B/aapt2" link -o w/a.apk -I "$P" --manifest w/AndroidManifest.xml
javac -source 11 -target 11 -cp "$P" -d w/out w/src/bad/Main.java
"$B/d8" --lib "$P" --output w w/out/bad/*.class
(cd w && zip -q a.apk classes.dex)
"$B/zipalign" -f 4 w/a.apk "bad-$1.apk"
rm -r w
