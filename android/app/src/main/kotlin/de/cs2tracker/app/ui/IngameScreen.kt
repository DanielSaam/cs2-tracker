package de.cs2tracker.app.ui

import android.content.Context
import android.os.Build
import android.os.SystemClock
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import de.cs2tracker.app.AppModel
import de.cs2tracker.app.data.BuyTip
import de.cs2tracker.app.data.EnemyEcon
import de.cs2tracker.app.data.GsiBomb
import de.cs2tracker.app.data.GsiState
import de.cs2tracker.app.data.MIN_PC_VERSION
import kotlinx.coroutines.delay

/**
 * Natives Ingame-HUD (wie der Reiter „Ingame“ im Dashboard, docs/gsi.md). Alle Werte kommen fertig vom Server
 * (Rundenuhr, Bombentimer, Kauf-Tipp, Gegner-Schätzung); die App zählt nur Uhr und Bombe mit eigener Uhr weiter.
 */
@Composable
fun IngameScreen(model: AppModel, adrRef: Double?, padding: PaddingValues) {
    val s = model.gsi
    // Uhr der Anzeige: 10× pro Sekunde, solange Uhr oder Bombe laufen, sonst jede Sekunde (Daten veraltet?)
    var now by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    val ticking = s?.clock != null || s?.bomb_timer != null
    LaunchedEffect(ticking, model.gsiAt) {
        while (true) {
            now = SystemClock.elapsedRealtime()
            delay(if (ticking) 100 else 1000)
        }
    }
    val age = model.gsiAge(now)
    val fresh = s?.map != null && age < model.gsiStale

    // Während eines Matches bleibt der Bildschirm an (nur solange dieser Reiter offen ist)
    val view = LocalView.current
    DisposableEffect(fresh) {
        view.keepScreenOn = fresh
        onDispose { view.keepScreenOn = false }
    }

    val bombLeft = if (fresh) s.bomb_timer?.left?.let { it - age } else null
    BombVibration(model, s, bombLeft)

    LazyColumn(
        contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = padding.calculateTopPadding() + 8.dp,
            bottom = padding.calculateBottomPadding() + 16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (!fresh) {
            item { IdleCard(model, s, age) }
            return@LazyColumn
        }
        val clockLeft = s.clock?.left?.let { it - age }
        item { HeadCard(s, clockLeft, bombLeft) }
        if (model.pcOld) item { OldPcCard() }
        if (s.map.phase == "gameover") {
            item { EndCard(s) }
            item { MatchCard(s, adrRef) }
            if (s.here?.error == null && s.here?.map != null) item { TipsCard(s) }
            return@LazyColumn
        }
        val buyFirst = s.round?.phase == "freezetime"
        if (buyFirst) {
            s.buy?.let { item { BuyCard(it, true) } }
            enemyShown(s)?.let { item { EnemyCard(s, it) } }
            item { MeCard(s) }
        } else {
            item { MeCard(s) }
            s.buy?.let { item { BuyCard(it, false) } }
            enemyShown(s)?.let { item { EnemyCard(s, it) } }
        }
        item { MatchCard(s, adrRef) }
        if (s.here?.error == null && s.here?.map != null) item { TipsCard(s) }
        item { Muted("Todesorte auf dem Radar zeigt der Reiter Ingame im Dashboard.", Modifier.padding(horizontal = 4.dp)) }
    }
}

// ---- Vibration beim Bombentimer: gelegt, „nur mit Kit“ (ohne Kit zu spät), „zu spät“

@Composable
private fun BombVibration(model: AppModel, s: GsiState?, left: Double?) {
    val ctx = LocalContext.current
    val b = s?.bomb_timer
    val stage = if (left == null || b == null) -1 else bombStage(left, b)
    // Pro gelegter Bombe (Match + Runde) jede Stufe nur einmal
    val key = "${s?.match}/${s?.round?.n}"
    var done by remember { mutableStateOf("" to -1) }
    LaunchedEffect(stage, key) {
        if (stage < 0 || !model.store.vibrate) return@LaunchedEffect
        val last = if (done.first == key) done.second else -1
        if (stage > last) {
            // Erst beim Wechsel vibrieren; öffnet man die App mitten im Timer, nur die aktuelle Stufe melden
            vibrate(ctx, when (stage) {
                0 -> longArrayOf(0, 120, 80, 120)          // gelegt
                1 -> longArrayOf(0, 350)                   // nur noch mit Kit
                else -> longArrayOf(0, 120, 60, 120, 60, 400)   // zu spät
            })
            done = key to stage
        }
    }
}

private fun vibrate(ctx: Context, pattern: LongArray) {
    val v: Vibrator? = if (Build.VERSION.SDK_INT >= 31) {
        (ctx.getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as? VibratorManager)?.defaultVibrator
    } else {
        @Suppress("DEPRECATION")
        ctx.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
    }
    if (v?.hasVibrator() != true) return
    v.vibrate(VibrationEffect.createWaveform(pattern, -1))
}

// ---- Karten

@Composable
private fun IdleCard(model: AppModel, s: GsiState?, age: Double) {
    Card(title = "Ingame") {
        Text("Während eines Matches siehst du hier live Rundenstand, Rundenuhr, Bombentimer, Geld, Ausrüstung und " +
            "einen Kauf-Tipp. Am besten das Handy neben die Tastatur legen: Der Bildschirm bleibt dann an.", fontSize = 14.sp)
        val st = when {
            s == null || model.gsiAt == 0L -> "Noch keine Daten von CS2. Eingerichtet wird am PC im Dashboard-Reiter „Ingame“."
            s.map == null && age < model.gsiStale -> "CS2 läuft, du bist gerade in keinem Match."
            else -> "Letzte Daten vor ${agoText(age)}, CS2 ist wohl geschlossen."
        }
        Muted(st)
        if (model.pcOld) Muted(OLD_PC)
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(Modifier.width(8.dp).height(8.dp).background(if (model.live) C.good else C.bad, RoundedCornerShape(4.dp)))
            Muted(if (model.live) "Live-Verbindung zum PC steht" else "Keine Live-Verbindung zum PC (versuche es weiter …)")
        }
        VibrateSwitch(model)
    }
}

private val OLD_PC = "Das PC-Programm ist älter als $MIN_PC_VERSION: Rundenuhr, Bombentimer und Kauf-Tipp fehlen. " +
    "Bitte am PC aktualisieren (Update-Knopf im Dashboard)."

@Composable
private fun OldPcCard() {
    Card(title = "PC-Programm zu alt") { Text(OLD_PC, fontSize = 14.sp) }
}

@Composable
private fun VibrateSwitch(model: AppModel) {
    var on by remember { mutableStateOf(model.store.vibrate) }
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
        Text("Vibrieren beim Bombentimer", fontSize = 14.sp, modifier = Modifier.weight(1f))
        Switch(on, { on = it; model.store.vibrate = it },
            colors = SwitchDefaults.colors(checkedTrackColor = C.accent, checkedThumbColor = C.bg))
    }
}

@Composable
private fun HeadCard(s: GsiState, clockLeft: Double?, bombLeft: Double?) {
    val m = s.map ?: return
    val rd = s.round
    val side = s.me?.team
    val (kind, phase, sub) = phaseText(s)
    val edge = when (kind) { "won" -> C.good; "lost" -> C.bad; "bomb" -> C.bad; "buy" -> C.good; else -> C.accent }
    Card(edge = edge) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(mapName(m.name), fontSize = 20.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            Muted(IG_MODES[m.mode] ?: m.mode)
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            SideScore("CT", m.ct, side == "CT", C.ct, Modifier.weight(1f))
            Column(Modifier.weight(1.5f), horizontalAlignment = Alignment.CenterHorizontally) {
                if (clockLeft != null) {
                    val l = clockLeft.coerceAtLeast(0.0)
                    val c = if (s.clock?.phase == "freezetime") C.good else if (kotlin.math.ceil(l) <= 10) C.bad else C.text
                    Text(clockText(l), color = c, fontSize = 30.sp, fontWeight = FontWeight.Bold, fontFamily = FontFamily.Monospace)
                }
                Muted("Runde ${if ((rd?.n ?: 0) > 0) rd!!.n else m.round + 1}")
                if (bombLeft == null) {
                    if (phase.isNotEmpty()) Text(phase, color = when (kind) {
                        "won", "buy" -> C.good; "lost", "bomb" -> C.bad; else -> C.text
                    }, fontWeight = FontWeight.Bold, fontSize = 15.sp, textAlign = TextAlign.Center)
                    if (sub.isNotEmpty()) Muted(sub)
                }
            }
            SideScore("T", m.t, side == "T", C.t, Modifier.weight(1f))
        }
        if (bombLeft != null && s.bomb_timer != null) BombTimer(bombLeft, s.bomb_timer)
        if (m.wins.isNotEmpty()) RoundHistory(m.wins, if (m.mode == "scrimcomp2v2") 8 else 12)
    }
}

@Composable
private fun SideScore(label: String, score: Int, me: Boolean, color: Color, modifier: Modifier) {
    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally) {
        Text(if (me) "$label · du" else label, color = color, fontSize = 12.sp, fontWeight = if (me) FontWeight.Bold else FontWeight.Normal)
        Text("$score", color = color, fontSize = 34.sp, fontWeight = FontWeight.Bold)
    }
}

@Composable
private fun BombTimer(left: Double, b: GsiBomb) {
    val l = left.coerceAtLeast(0.0)
    val stage = bombStage(l, b)
    val c = when (stage) { 0 -> C.good; 1 -> C.meh; else -> C.bad }
    Column(
        Modifier.fillMaxWidth().border(1.dp, c, RoundedCornerShape(4.dp)).padding(10.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text("💣 " + fmt(l, 1).replace('.', ','), color = c, fontSize = 40.sp, fontWeight = FontWeight.Bold, fontFamily = FontFamily.Monospace)
        Box(Modifier.fillMaxWidth().height(8.dp).background(C.panel2, RoundedCornerShape(4.dp))) {
            Box(Modifier.fillMaxWidth((l / b.timer).toFloat().coerceIn(0f, 1f)).fillMaxHeight().background(c, RoundedCornerShape(4.dp)))
        }
        Text(when (stage) { 0 -> "ohne Kit möglich"; 1 -> "nur mit Kit"; else -> "zu spät" }, color = c,
            fontSize = 15.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 6.dp))
        Muted("Entschärfen: ohne Kit ${fmt(b.nokit, 0)} s, mit Kit ${fmt(b.kit, 0)} s")
    }
}

@Composable
private fun RoundHistory(wins: List<String>, half: Int) {
    Row(Modifier.fillMaxWidth().height(10.dp), horizontalArrangement = Arrangement.spacedBy(2.dp)) {
        wins.forEachIndexed { i, w ->
            if (i == half) Box(Modifier.width(4.dp))
            Box(Modifier.weight(1f).fillMaxHeight().background(if (w.startsWith("ct")) C.ct else C.t, RoundedCornerShape(1.dp)))
        }
        // Platz für noch nicht gespielte Runden, damit die Balken nicht zu breit werden
        val rest = (2 * half - wins.size).coerceAtLeast(0)
        if (rest > 0) Box(Modifier.weight(rest.toFloat()))
    }
}

@Composable
private fun BuyCard(b: BuyTip, now: Boolean) {
    val c = when (b.k) { "full", "all" -> C.good; "force" -> C.meh; "pistol" -> C.accent; else -> C.ct }
    Card(title = "Kaufen", edge = if (now) c else C.line) {
        Text(b.h, color = c, fontSize = 22.sp, fontWeight = FontWeight.Bold)
        Text(b.t, fontSize = 14.sp)
    }
}

private fun enemyShown(s: GsiState): EnemyEcon? =
    s.enemy?.takeIf { it.level in ECON_LEVELS && s.map?.phase != "gameover" }

@Composable
private fun EnemyCard(s: GsiState, e: EnemyEcon) {
    val nxt = s.round?.phase == "over" || s.map?.phase == "intermission"
    // Farbe aus eigener Sicht: Eco der Gegner ist gut für dich, voller Kauf gefährlich
    val c = when (e.level) { "eco" -> C.good; "eco_force", "force" -> C.meh; "full" -> C.bad; else -> C.muted }
    Card(title = "Gegner" + (if (nxt && e.round != null) " · Runde ${e.round}" else "") + " · Schätzung", edge = c) {
        Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(ECON_LEVELS[e.level] ?: e.level, color = c, fontSize = 20.sp, fontWeight = FontWeight.Bold)
            e.money?.let { Muted("≈ ${money(it)} pro Spieler") }
        }
        e.why.forEach { Text(it, fontSize = 13.sp) }
        val ae = s.here?.anti_eco
        if ((e.level == "eco" || e.level == "eco_force") && s.here?.anti_eco_weak == true && ae != null && ae.size == 2 && ae[0] > 0) {
            Text("Gegen Eco gewinnt ihr nur ${pct(ae[1].toDouble() / ae[0])} (${ae[0]} Runden). Nicht einzeln peeken: zusammen " +
                "spielen und auf Distanz bleiben, Pistolen sind auf kurze Distanz gefährlich.", color = C.meh, fontSize = 13.sp)
        }
        val loss = e.loss?.let { "Verlustbonus-Stufe geschätzt $it" + (e.loss_gsi?.let { g -> ", laut CS2 $g" } ?: "") + ". " } ?: ""
        Muted(loss + "Gerechnet aus Rundenergebnissen, Verlust- und Bombenbonus. Kills, Überlebende und gerettete Waffen der Gegner zeigt CS2 dir nicht.")
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MeCard(s: GsiState) {
    val me = s.me
    if (me == null) {
        Card(title = "Du") {
            Muted(if (s.spec.isNotEmpty()) "Du schaust ${s.spec} zu. Deine Werte kommen, sobald du wieder spielst." else "Noch keine eigenen Daten.")
        }
        return
    }
    val dead = me.health <= 0 || s.spec.isNotEmpty()
    Card(title = "Du" + if (me.name.isNotEmpty()) " · ${me.name}" else "", edge = if (dead) C.muted else C.accent) {
        if (dead) Text("Tot" + if (s.spec.isNotEmpty()) " · du schaust ${s.spec} zu" else "", color = C.bad, fontWeight = FontWeight.Bold)
        Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(money(me.money), color = C.good, fontSize = 28.sp, fontWeight = FontWeight.Bold)
            Muted("Ausrüstung ${money(me.equip)}", Modifier.padding(bottom = 4.dp))
        }
        val hc = when { me.health > 50 -> C.good; me.health > 20 -> C.meh; else -> C.bad }
        Bar(me.health / 100f, hc, "${me.health} HP")
        Bar(me.armor / 100f, C.ct, "${me.armor} Weste" + (if (me.helmet) " + Helm" else "") +
            if (me.team == "CT") (if (me.kit) " · Defuse-Kit" else " · kein Kit") else "")
        val weap = me.weapons.filter { it.type != "Knife" }
        if (weap.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            weap.forEach { w ->
                val ammo = when {
                    w.type == "Grenade" -> if ((w.reserve ?: 0) > 1) "×${w.reserve}" else ""
                    w.clip != null -> "${w.clip}/${w.reserve ?: "–"}"
                    else -> ""
                }
                Text(
                    itemName(w.name) + if (ammo.isNotEmpty()) " $ammo" else "",
                    fontSize = 13.sp,
                    color = if (w.active) C.bg else C.text,
                    modifier = Modifier
                        .background(if (w.active) C.accent else C.panel2, RoundedCornerShape(3.dp))
                        .padding(horizontal = 8.dp, vertical = 3.dp),
                )
            }
        }
        Text("Diese Runde: ${me.rk} Kill${if (me.rk == 1) "" else "s"}" + (if (me.rhs > 0) " (${me.rhs} HS)" else "") +
            " · ${me.rdmg} Schaden", fontSize = 14.sp)
        val now = s.nades?.now?.filterValues { it > 0 }.orEmpty()
        if (now.isNotEmpty()) {
            val sum = now.values.sum()
            Text("$sum Granate${if (sum == 1) "" else "n"} nicht geworfen: " +
                now.entries.joinToString { (k, n) -> itemName(k) + if (n > 1) " ×$n" else "" }, color = C.meh, fontSize = 13.sp)
        }
    }
}

@Composable
private fun Bar(frac: Float, color: Color, label: String) {
    Box(Modifier.fillMaxWidth().height(22.dp).background(C.panel2, RoundedCornerShape(3.dp))) {
        Box(Modifier.fillMaxWidth(frac.coerceIn(0f, 1f)).fillMaxHeight().background(color.copy(alpha = 0.45f), RoundedCornerShape(3.dp)))
        Text(label, fontSize = 13.sp, fontWeight = FontWeight.Bold, modifier = Modifier.align(Alignment.CenterStart).padding(start = 8.dp))
    }
}

@Composable
private fun MatchCard(s: GsiState, adrRef: Double?) {
    val st = s.me?.stats
    val kd = st?.let { if (it.d > 0) it.k.toDouble() / it.d else it.k.toDouble() }
    val h = s.here
    val avg = when {
        (h?.map?.n ?: 0) > 0 && h?.map?.rating != null -> h.map.rating to "hier"
        (h?.all?.n ?: 0) > 0 && h?.all?.rating != null -> h.all.rating to "gesamt"
        else -> null
    }
    Card(title = "Dieses Match") {
        Row(Modifier.fillMaxWidth()) {
            Stat("K / A / D", st?.let { "${it.k}/${it.a}/${it.d}" } ?: "–", Modifier.weight(1f))
            Stat("Rating ≈", fmt(s.rating), Modifier.weight(1f),
                color = if (s.rating == null || avg == null) C.text else if (s.rating >= avg.first) C.good else C.bad,
                extra = avg?.let { "Ø ${fmt(it.first)} ${it.second}" }, extraBelow = true)
            Stat("K/D", fmt(kd), Modifier.weight(1f))
        }
        Row(Modifier.fillMaxWidth()) {
            Stat("ADR", fmt(s.adr, 0), Modifier.weight(1f),
                color = if (s.adr == null || adrRef == null) C.text else if (s.adr >= adrRef) C.good else C.bad,
                extra = adrRef?.let { "Richtwert ${fmt(it, 0)}" }, extraBelow = true)
            Stat("HS %", pct(s.hs), Modifier.weight(1f))
            Stat("MVPs", st?.mvps?.toString() ?: "–", Modifier.weight(1f))
        }
        // Laufende Ziele: Wert in diesem Match (live messbar nur ADR, HS %, Rating, K/D) neben dem Stand seit Zielbeginn
        h?.goals?.take(2)?.forEach { g ->
            val v = when (g.metric) { "adr" -> s.adr; "hs" -> s.hs; "rating" -> s.rating; "kd" -> kd; else -> null }
            val ok = v != null && g.target != null && (if (g.higher) v >= g.target else v <= g.target)
            val vt = v?.let { if (g.metric == "hs") pct(it) else if (g.metric == "adr") fmt(it, 0) else fmt(it) }
            Column {
                Text("🎯 ${g.label} ${if (g.higher) "≥" else "≤"} ${g.target_fmt ?: ""}" +
                    (vt?.let { " · dieses Match $it" } ?: ""), fontSize = 13.sp, fontWeight = FontWeight.Bold,
                    color = if (v == null) C.text else if (ok) C.good else C.bad)
                Muted("bisher ${g.value_fmt ?: "–"} (${g.done}/${g.matches} Matches)")
            }
        }
        if (s.rounds.isNotEmpty()) RoundDamage(s.rounds, adrRef)
        val parts = mutableListOf(
            if (s.adr_n > 0) "ADR und HS % über ${s.adr_n} Runde${if (s.adr_n == 1) "" else "n"}, die der Tracker mitbekommen hat."
            else "ADR und HS % gibt es ab der ersten abgeschlossenen Runde."
        )
        if (s.rating != null) parts += "Rating geschätzt wie bei den Demos über ${s.rating_n} Runde${if (s.rating_n == 1) "" else "n"}" +
            (if (s.rating_full) "" else ", Mehrfach-Kills nur aus den mitbekommenen") + "."
        s.nades?.takeIf { it.rounds > 0 }?.let { n ->
            parts += "Ungenutzte Granaten: ${n.left}" + if (n.left > 0) " in ${n.with} von ${n.rounds} Runden, die du überlebt hast."
            else " in ${n.rounds} überlebten Runde${if (n.rounds == 1) "" else "n"}."
        }
        Muted(parts.joinToString(" "))
    }
}

/** Schaden pro mitgezählter Runde als Balken (grün ab Richtwert ADR). */
@Composable
private fun RoundDamage(rounds: List<List<Int>>, ref: Double?) {
    val max = maxOf(100, rounds.maxOf { it.getOrElse(1) { 0 } })
    Row(Modifier.fillMaxWidth().height(40.dp), horizontalArrangement = Arrangement.spacedBy(2.dp), verticalAlignment = Alignment.Bottom) {
        rounds.forEach { r ->
            val d = r.getOrElse(1) { 0 }
            Box(Modifier.weight(1f).fillMaxHeight((d.toFloat() / max).coerceIn(0.03f, 1f))
                .background(if (ref != null && d >= ref) C.good else C.muted, RoundedCornerShape(1.dp)))
        }
        // Platz für ein ganzes Match (24 Runden), damit wenige Runden keine riesigen Balken werden
        val rest = (24 - rounds.size).coerceAtLeast(0)
        if (rest > 0) Box(Modifier.weight(rest.toFloat()))
    }
}

@Composable
private fun TipsCard(s: GsiState) {
    val h = s.here ?: return
    val mp = h.map ?: return
    Card(title = "Tipps für ${mapName(s.map?.name)}") {
        Muted(if (mp.n > 0) "${mp.n} Match${if (mp.n == 1) "" else "es"} hier · ${pct((mp.won ?: 0).toDouble() / mp.n)} gewonnen · " +
            "Rating ${fmt(mp.rating)} · ADR ${fmt(mp.adr, 0)}"
        else "Auf dieser Map hast du noch keine ausgewerteten Matches, die Tipps gelten über alle Maps.")
        if (h.tips.isEmpty()) Muted("Keine Kennzahl liegt unter dem Richtwert 👍")
        h.tips.forEach { t ->
            Column {
                Text("• ${t.text}", fontSize = 14.sp)
                Muted("${t.label} ${if (t.map) "hier" else "insgesamt"}: ${t.value ?: "–"} (Richtwert ${t.ref ?: "–"})", Modifier.padding(start = 10.dp))
            }
        }
    }
}

@Composable
private fun EndCard(s: GsiState) {
    val m = s.map ?: return
    val side = s.me?.team
    val mine = when (side) { "CT" -> m.ct; "T" -> m.t; else -> null }
    val other = when (side) { "CT" -> m.t; "T" -> m.ct; else -> null }
    val (c, res) = when {
        mine == null || other == null -> C.text to "Match vorbei"
        mine > other -> C.good to "Gewonnen"
        mine < other -> C.bad to "Verloren"
        else -> C.text to "Unentschieden"
    }
    Card(title = "Match vorbei", edge = c) {
        Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(res, color = c, fontSize = 26.sp, fontWeight = FontWeight.Bold)
            if (mine != null) Text("$mine : $other", fontSize = 22.sp, modifier = Modifier.padding(bottom = 2.dp))
        }
        s.me?.stats?.let { Text("K/A/D ${it.k}/${it.a}/${it.d} · MVPs ${it.mvps}", fontSize = 14.sp) }
        val h = s.here
        val avg = when {
            (h?.map?.n ?: 0) > 0 && h?.map?.rating != null -> h.map.rating to "auf der Map"
            (h?.all?.n ?: 0) > 0 && h?.all?.rating != null -> h.all.rating to "insgesamt"
            else -> null
        }
        s.rating?.let { r ->
            Text("Rating ≈ ${fmt(r)}" + (avg?.let { " (${if (r >= it.first) "über" else "unter"} deinem Schnitt ${fmt(it.first)} ${it.second})" } ?: ""),
                fontSize = 14.sp, color = if (avg == null) C.text else if (r >= avg.first) C.good else C.bad)
        }
        // ADR nur, wenn > 0: CS2 schickt den Schaden als Spieler vermutlich nicht (docs/gsi.md, ADR-Frage)
        if ((s.adr ?: 0.0) > 0) Text("ADR ${fmt(s.adr, 0)} · HS % ${pct(s.hs)}", fontSize = 14.sp)
        else if (s.hs != null) Text("HS % ${pct(s.hs)}", fontSize = 14.sp)
        s.nades?.takeIf { it.rounds > 0 && it.left > 0 }?.let {
            Text("Ungenutzte Granaten ${it.left} in ${it.with} von ${it.rounds} überlebten Runden", fontSize = 14.sp)
        }
        val best = s.rounds.filter { it.size >= 4 && (it[2] > 0 || it[1] > 0) }
            .sortedWith(compareByDescending<List<Int>> { it[2] }.thenByDescending { it[1] }).take(3)
        if (best.isNotEmpty()) {
            Muted("Beste Runden")
            best.forEach { (n, d, k, hs) ->
                Text("Runde $n: $k Kill${if (k == 1) "" else "s"}" + (if (hs > 0) " ($hs HS)" else "") + (if (d > 0) ", $d Schaden" else ""), fontSize = 14.sp)
            }
        }
        Muted("Die genaue Auswertung kommt mit der Demo, sobald der PC sie geladen hat.")
    }
}

// ---- Texte

/** Phase für den Kopf: (Art für die Farbe, Text, Zusatz) wie igPhase() im Dashboard. */
private fun phaseText(s: GsiState): Triple<String, String, String> {
    val m = s.map ?: return Triple("", "", "")
    val rd = s.round
    val side = s.me?.team
    return when {
        m.phase == "warmup" -> Triple("", "Aufwärmen", "")
        m.phase == "intermission" -> Triple("", "Halbzeit", "")
        m.phase == "gameover" -> Triple("", "Match vorbei", "")
        rd?.bomb == "planted" -> Triple("bomb", "Bombe liegt", "")
        rd?.phase == "over" -> {
            val what = when (rd.bomb) { "exploded" -> "Bombe explodiert"; "defused" -> "Bombe entschärft"; else -> "" }
            val win = rd.win.takeIf { it == "CT" || it == "T" }
            when {
                win == null -> Triple("", "Rundenende", what)
                side == "CT" || side == "T" -> if (win == side) Triple("won", "Runde gewonnen", what) else Triple("lost", "Runde verloren", what)
                else -> Triple("", "Runde an $win", what)
            }
        }
        rd?.phase == "freezetime" -> Triple("buy", "Kaufzeit", "")
        rd?.phase == "live" -> Triple("", "Runde läuft", "")
        else -> Triple("", "", "")
    }
}

private val IG_MODES = mapOf(
    "competitive" to "Competitive", "premier" to "Premier", "scrimcomp2v2" to "Wingman", "casual" to "Casual",
    "deathmatch" to "Deathmatch", "gungameprogressive" to "Arms Race", "survival" to "Danger Zone",
)

private val ECON_LEVELS = mapOf(
    "pistol" to "Pistolenrunde", "eco" to "Eco", "eco_force" to "Eco oder Force", "force" to "Force-Buy", "full" to "Voller Kauf",
)
