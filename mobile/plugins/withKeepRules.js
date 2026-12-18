// R8 (release minify) strips the generated Room/WorkManager constructors: the app then crashes at start with
// "NoSuchMethodException: androidx.work.impl.WorkDatabase_Impl.<init>". Keep them.
const { withDangerousMod } = require('@expo/config-plugins');
const fs = require('fs');
const path = require('path');

const MARK = '# jasper-keep-rules';
const RULES = `${MARK}
-keep class * extends androidx.room.RoomDatabase { <init>(); }
-keep class androidx.work.impl.** { *; }
-keep class androidx.work.** { *; }
-keep class androidx.startup.** { *; }
-keep class * extends androidx.startup.Initializer { *; }
`;

module.exports = function withKeepRules(config) {
  return withDangerousMod(config, ['android', async (c) => {
    const f = path.join(c.modRequest.platformProjectRoot, 'app', 'proguard-rules.pro');
    const cur = fs.existsSync(f) ? fs.readFileSync(f, 'utf8') : '';
    if (!cur.includes(MARK)) fs.writeFileSync(f, cur + '\n' + RULES);
    return c;
  }]);
};
