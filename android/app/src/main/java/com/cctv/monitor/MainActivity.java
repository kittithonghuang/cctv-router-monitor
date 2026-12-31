package com.cctv.monitor;

import android.annotation.SuppressLint;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.FileProvider;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;

import com.google.android.material.bottomnavigation.BottomNavigationView;
import com.google.android.material.button.MaterialButton;
import com.google.android.material.card.MaterialCardView;
import com.google.android.material.materialswitch.MaterialSwitch;
import com.google.android.material.textfield.TextInputLayout;
import com.journeyapps.barcodescanner.ScanContract;
import com.journeyapps.barcodescanner.ScanOptions;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;

public class MainActivity extends AppCompatActivity {

    private static final String PREFS = "cctv_mobile_prefs";
    private static final String KEY_SAVED_SERVERS = "saved_servers_v1";
    private static final String GITHUB_LATEST_API = "https://api.github.com/repos/kittithonghuang/cctv-router-monitor/releases/latest";
    private static final String FALLBACK_APK_URL = "https://github.com/kittithonghuang/cctv-router-monitor/releases/latest/download/CCTV-Monitor-Mobile.apk";
    private static final int PROBE_TIMEOUT_MS = 2600;

    private View rootLayout;
    private View contentContainer;
    private View headerBar;
    private View headerDivider;
    private View barQuickServers;
    private LinearLayout llQuickServers;
    private View bottomNavDivider;
    private View bannerUpdate;
    private TextView tvHeaderTitle;
    private TextView tvBannerUpdate;
    private MaterialButton btnBannerUpdateNow;
    private MaterialButton btnBannerDismiss;
    private WebView webView;
    private ScrollView panelSettings;
    private ScrollView panelOffline;
    private ProgressBar progressBar;
    private View viewStatusDot;
    private TextView tvModeStatus;
    private TextView tvOfflineUrl;
    private TextView tvTestResult;
    private TextView tvServerCount;
    private TextView tvThemeDesc;
    private MaterialButton btnScanQrTop, btnScanQrBig, btnToggleMode, btnThemeTop, btnReload;
    private MaterialButton btnRetryOffline, btnSwitchOffline, btnScanOffline, btnVpnOffline;
    private MaterialButton btnRefreshServers, btnToggleManual, btnTestConnect, btnSaveConnect;
    private MaterialButton btnOpenTailscale, btnOpenTelegram;
    private EditText etServerName, etLanIp, etVpnIp, etPort;
    private TextInputLayout tilServerName, tilLanIp, tilVpnIp, tilPort;
    private MaterialSwitch swAutoFailover;
    private MaterialSwitch swAutoUpdate;
    private MaterialSwitch swDarkMode;
    private MaterialCardView cardSavedServers, cardAutoUpdate, cardVpn, cardTheme, cardManual, cardOffline;
    private View boxCurVer, boxLatestVer;
    private TextView tvAppVersion, tvInstalledVerBox, tvLatestVerBox, tvUpdateStatus, tvUpdateProgress;
    private ProgressBar pbUpdate;
    private MaterialButton btnCheckUpdate, btnForceUpdate;
    private LinearLayout llSavedServers;
    private BottomNavigationView bottomNav;

    private SharedPreferences prefs;
    private boolean useVpn = false;
    private boolean autoFailover = true;
    private boolean autoUpdateEnabled = true;
    private boolean darkMode = true;
    private boolean syncingThemeSwitch = false;
    private String currentTab = "live";
    private String loadedServerUrl = "";
    private boolean serverReachable = false;
    private boolean viewerOpen = false;
    private boolean isFullscreen = false;
    private boolean syncingNavFromJs = false;
    private boolean updateBannerVisible = false;
    private boolean updateDownloading = false;
    private String latestFoundVersion = "";
    private String latestFoundApkUrl = "";
    private String latestFoundNotes = "";
    private AlertDialog customUpdateDialog = null;
    private ProgressBar dlgPbUpdate = null;
    private TextView dlgTvProgress = null;
    private MaterialButton dlgBtnNow = null;
    private String cachedTelegramUrl = "";
    private File pendingInstallApk = null;
    private long lastLatencyMs = -1;
    private ConnectionState lastConnectionState = ConnectionState.CONNECTING;

    private final ExecutorService ioPool = Executors.newSingleThreadExecutor();
    private final ExecutorService updatePool = Executors.newSingleThreadExecutor();
    private final ExecutorService serverProbePool = Executors.newFixedThreadPool(4);
    private final Map<String, ServerLiveState> serverHealthMap = new ConcurrentHashMap<>();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final AtomicInteger connectSeq = new AtomicInteger(0);

    private static final class ServerLiveState {
        final boolean checked;
        final boolean online;
        final long latencyMs;

        ServerLiveState(boolean checked, boolean online, long latencyMs) {
            this.checked = checked;
            this.online = online;
            this.latencyMs = latencyMs;
        }
    }

    private static final class ServerProfile {
        String name;
        String lanIp;
        String vpnIp;
        String port;
        String platform;

        ServerProfile(String name, String lanIp, String vpnIp, String port, String platform) {
            this.name = name == null ? "" : name.trim();
            this.lanIp = lanIp == null ? "" : lanIp.trim();
            this.vpnIp = vpnIp == null ? "" : vpnIp.trim();
            this.port = (port == null || port.trim().isEmpty()) ? "8088" : port.trim();
            this.platform = platform == null ? "" : platform.trim();
        }

        String displayTitle() {
            if (!name.isEmpty()) return name;
            if (!platform.isEmpty()) return "เซิร์ฟเวอร์ " + platform + " (" + lanIp + ")";
            return "เซิร์ฟเวอร์ (" + lanIp + ")";
        }

        JSONObject toJson() {
            JSONObject o = new JSONObject();
            try {
                o.put("name", name);
                o.put("lan_ip", lanIp);
                o.put("vpn_ip", vpnIp);
                o.put("port", port);
                o.put("platform", platform);
            } catch (Exception ignored) {
            }
            return o;
        }

        static ServerProfile fromJson(JSONObject o) {
            return new ServerProfile(
                    o.optString("name", ""),
                    o.optString("lan_ip", ""),
                    o.optString("vpn_ip", ""),
                    o.optString("port", "8088"),
                    o.optString("platform", "")
            );
        }
    }

    private final ActivityResultLauncher<ScanOptions> qrLauncher =
            registerForActivityResult(new ScanContract(), result -> {
                if (result.getContents() != null) {
                    applyScannedQr(result.getContents().trim());
                }
            });

    private final class AndroidBridge {
        @JavascriptInterface
        public void setKeepScreenOn(boolean enable) {
            mainHandler.post(() -> {
                if (isFinishing() || isDestroyed()) return;
                if (enable) {
                    getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                } else {
                    getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                }
            });
        }

        @JavascriptInterface
        public void setViewerOpen(boolean open) {
            viewerOpen = open;
            if (!open) {
                mainHandler.post(() -> applyNativeFullscreen(false));
            }
        }

        @JavascriptInterface
        public void setFullscreen(boolean on) {
            mainHandler.post(() -> applyNativeFullscreen(on));
        }

        @JavascriptInterface
        public void syncBottomNav(String tab) {
            mainHandler.post(() -> {
                if (isFinishing() || isDestroyed()) return;
                syncingNavFromJs = true;
                try {
                    if ("recs".equals(tab)) {
                        currentTab = "recs";
                        bottomNav.setSelectedItemId(R.id.nav_recs);
                    } else if ("live".equals(tab)) {
                        currentTab = "live";
                        bottomNav.setSelectedItemId(R.id.nav_live);
                    }
                } finally {
                    syncingNavFromJs = false;
                }
            });
        }

        @JavascriptInterface
        public void openExternalUrl(String url) {
            if (url == null || !(url.startsWith("http://") || url.startsWith("https://"))) return;
            mainHandler.post(() -> {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                } catch (Exception ignored) {
                }
            });
        }

        @JavascriptInterface
        public void openTelegram(String botUrl) {
            mainHandler.post(() -> openTelegramApp(botUrl));
        }

        @JavascriptInterface
        public void setTheme(String mode) {
            final boolean isDark = !"light".equals(mode);
            mainHandler.post(() -> {
                if (isFinishing() || isDestroyed()) return;
                darkMode = isDark;
                prefs.edit().putBoolean("dark_mode", darkMode).apply();
                applyNativeTheme(darkMode, false);
            });
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        useVpn = prefs.getBoolean("use_vpn", false);
        autoFailover = prefs.getBoolean("auto_failover", true);
        autoUpdateEnabled = prefs.getBoolean("auto_update", true);
        darkMode = prefs.getBoolean("dark_mode", true);
        cachedTelegramUrl = prefs.getString("telegram_url", "");

        rootLayout = findViewById(R.id.rootLayout);
        contentContainer = findViewById(R.id.contentContainer);
        headerBar = findViewById(R.id.headerBar);
        tvHeaderTitle = findViewById(R.id.tvHeaderTitle);
        headerDivider = findViewById(R.id.headerDivider);
        barQuickServers = findViewById(R.id.barQuickServers);
        llQuickServers = findViewById(R.id.llQuickServers);
        bottomNavDivider = findViewById(R.id.bottomNavDivider);
        bannerUpdate = findViewById(R.id.bannerUpdate);
        tvBannerUpdate = findViewById(R.id.tvBannerUpdate);
        btnBannerUpdateNow = findViewById(R.id.btnBannerUpdateNow);
        btnBannerDismiss = findViewById(R.id.btnBannerDismiss);
        webView = findViewById(R.id.webView);
        panelSettings = findViewById(R.id.panelSettings);
        panelOffline = findViewById(R.id.panelOffline);
        progressBar = findViewById(R.id.progressBar);
        viewStatusDot = findViewById(R.id.viewStatusDot);
        tvModeStatus = findViewById(R.id.tvModeStatus);
        tvOfflineUrl = findViewById(R.id.tvOfflineUrl);
        tvTestResult = findViewById(R.id.tvTestResult);
        tvServerCount = findViewById(R.id.tvServerCount);
        tvThemeDesc = findViewById(R.id.tvThemeDesc);
        btnScanQrTop = findViewById(R.id.btnScanQrTop);
        btnScanQrBig = findViewById(R.id.btnScanQrBig);
        btnToggleMode = findViewById(R.id.btnToggleMode);
        btnThemeTop = findViewById(R.id.btnThemeTop);
        btnReload = findViewById(R.id.btnReload);
        btnRetryOffline = findViewById(R.id.btnRetryOffline);
        btnSwitchOffline = findViewById(R.id.btnSwitchOffline);
        btnScanOffline = findViewById(R.id.btnScanOffline);
        btnVpnOffline = findViewById(R.id.btnVpnOffline);
        btnRefreshServers = findViewById(R.id.btnRefreshServers);
        btnToggleManual = findViewById(R.id.btnToggleManual);
        View llManualBody = findViewById(R.id.llManualBody);
        if (btnToggleManual != null && llManualBody != null) {
            btnToggleManual.setOnClickListener(v -> {
                boolean open = llManualBody.getVisibility() != View.VISIBLE;
                llManualBody.setVisibility(open ? View.VISIBLE : View.GONE);
                btnToggleManual.setText(open ? "ซ่อนช่องแก้ไข IP / พอร์ต ▴" : "แก้ไข IP / พอร์ตด้วยตนเอง ▾");
            });
        }
        etServerName = findViewById(R.id.etServerName);
        etLanIp = findViewById(R.id.etLanIp);
        etVpnIp = findViewById(R.id.etVpnIp);
        etPort = findViewById(R.id.etPort);
        tilServerName = findViewById(R.id.tilServerName);
        tilLanIp = findViewById(R.id.tilLanIp);
        tilVpnIp = findViewById(R.id.tilVpnIp);
        tilPort = findViewById(R.id.tilPort);
        swAutoFailover = findViewById(R.id.swAutoFailover);
        swAutoUpdate = findViewById(R.id.swAutoUpdate);
        swDarkMode = findViewById(R.id.swDarkMode);
        cardSavedServers = findViewById(R.id.cardSavedServers);
        cardAutoUpdate = findViewById(R.id.cardAutoUpdate);
        cardVpn = findViewById(R.id.cardVpn);
        cardTheme = findViewById(R.id.cardTheme);
        cardManual = findViewById(R.id.cardManual);
        cardOffline = findViewById(R.id.cardOffline);
        boxCurVer = findViewById(R.id.boxCurVer);
        boxLatestVer = findViewById(R.id.boxLatestVer);
        tvAppVersion = findViewById(R.id.tvAppVersion);
        tvInstalledVerBox = findViewById(R.id.tvInstalledVerBox);
        tvLatestVerBox = findViewById(R.id.tvLatestVerBox);
        tvUpdateStatus = findViewById(R.id.tvUpdateStatus);
        tvUpdateProgress = findViewById(R.id.tvUpdateProgress);
        pbUpdate = findViewById(R.id.pbUpdate);
        btnCheckUpdate = findViewById(R.id.btnCheckUpdate);
        btnForceUpdate = findViewById(R.id.btnForceUpdate);
        llSavedServers = findViewById(R.id.llSavedServers);
        btnTestConnect = findViewById(R.id.btnTestConnect);
        btnSaveConnect = findViewById(R.id.btnSaveConnect);
        btnOpenTailscale = findViewById(R.id.btnOpenTailscale);
        btnOpenTelegram = findViewById(R.id.btnOpenTelegram);
        bottomNav = findViewById(R.id.bottomNav);

        // Android 15 edge-to-edge safe-area insets
        final int hdrPadTop = headerBar.getPaddingTop();
        final int hdrPadLeft = headerBar.getPaddingLeft();
        final int hdrPadRight = headerBar.getPaddingRight();
        final int hdrPadBottom = headerBar.getPaddingBottom();
        final int navPadBottom = bottomNav.getPaddingBottom();
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.rootLayout), (v, insets) -> {
            Insets sys = insets.getInsets(WindowInsetsCompat.Type.systemBars());
            headerBar.setPadding(hdrPadLeft, hdrPadTop + sys.top, hdrPadRight, hdrPadBottom);
            bottomNav.setPadding(0, 0, 0, navPadBottom + sys.bottom);
            return insets;
        });

        loadInputsFromPrefs();
        // Ensure current configured server (defaulting to main Windows PC LAN + Tailscale VPN for remote phones) appears immediately
        upsertSavedServer(new ServerProfile(
                prefs.getString("server_name", "Windows (เครื่องหลัก)"),
                prefs.getString("lan_ip", "192.168.0.8"),
                prefs.getString("vpn_ip", "100.96.88.17"),
                prefs.getString("port", "8088"),
                prefs.getString("server_platform", "Windows")
        ));
        renderSavedServers();

        swAutoFailover.setChecked(autoFailover);
        swAutoFailover.setOnCheckedChangeListener((btn, checked) -> {
            autoFailover = checked;
            prefs.edit().putBoolean("auto_failover", checked).apply();
        });

        String installedVer = getInstalledVersionName();
        tvHeaderTitle.setText("CCTV บ้าน v" + installedVer);
        tvAppVersion.setText("v" + installedVer);
        if (tvInstalledVerBox != null) tvInstalledVerBox.setText("v" + installedVer);
        if (tvLatestVerBox != null) tvLatestVerBox.setText("กำลังเช็ก...");
        swDarkMode.setChecked(darkMode);
        swDarkMode.setOnCheckedChangeListener((btn, checked) -> {
            if (syncingThemeSwitch) return;
            darkMode = checked;
            prefs.edit().putBoolean("dark_mode", darkMode).apply();
            applyNativeTheme(darkMode, true);
            Toast.makeText(this,
                    darkMode ? "โหมดกลางคืน (มืดถนอมสายตา)" : "โหมดกลางวัน (สว่าง)",
                    Toast.LENGTH_SHORT).show();
        });

        applyNativeTheme(darkMode, false);

        swAutoUpdate.setChecked(autoUpdateEnabled);
        swAutoUpdate.setOnCheckedChangeListener((btn, checked) -> {
            autoUpdateEnabled = checked;
            prefs.edit().putBoolean("auto_update", checked).apply();
            Toast.makeText(this,
                    checked ? "เปิดโหมดอัปเดตอัตโนมัติเมื่อมีเวอร์ชันใหม่แล้ว"
                            : "ปิดโหมดอัปเดตอัตโนมัติแล้ว (จะแจ้งเตือนให้คุณกดเลือกเอง)",
                    Toast.LENGTH_SHORT).show();
        });

        btnCheckUpdate.setOnClickListener(v -> {
            if (updateDownloading) return;
            if (!latestFoundApkUrl.isEmpty() && compareVersions(latestFoundVersion, getInstalledVersionName()) > 0) {
                showCustomUpdateDialog(latestFoundVersion, latestFoundApkUrl, latestFoundNotes, "GitHub Releases");
            } else {
                checkForAppUpdate(true);
            }
        });

        btnForceUpdate.setOnClickListener(v -> {
            if (updateDownloading) return;
            String url = latestFoundApkUrl.isEmpty() ? FALLBACK_APK_URL : latestFoundApkUrl;
            String ver = latestFoundVersion.isEmpty() ? getInstalledVersionName() : latestFoundVersion;
            showCustomUpdateDialog(ver, url, latestFoundNotes, "GitHub Releases");
        });

        btnBannerUpdateNow.setOnClickListener(v -> {
            if (updateDownloading) return;
            updateBannerVisible = false;
            bannerUpdate.setVisibility(View.GONE);
            String url = latestFoundApkUrl.isEmpty() ? FALLBACK_APK_URL : latestFoundApkUrl;
            String ver = latestFoundVersion.isEmpty() ? "ล่าสุด" : latestFoundVersion;
            showCustomUpdateDialog(ver, url, latestFoundNotes, "GitHub Releases");
        });

        btnBannerDismiss.setOnClickListener(v -> {
            updateBannerVisible = false;
            bannerUpdate.setVisibility(View.GONE);
        });

        configureWebView();

        View.OnClickListener openScanner = v -> startQrScan();
        btnScanQrTop.setOnClickListener(openScanner);
        btnScanQrBig.setOnClickListener(openScanner);
        btnScanOffline.setOnClickListener(openScanner);

        View.OnClickListener toggleModeAction = v -> toggleNetworkMode();
        btnToggleMode.setOnClickListener(toggleModeAction);
        btnSwitchOffline.setOnClickListener(toggleModeAction);

        if (btnThemeTop != null) {
            btnThemeTop.setOnClickListener(v -> {
                darkMode = !darkMode;
                prefs.edit().putBoolean("dark_mode", darkMode).apply();
                applyNativeTheme(darkMode, true);
                Toast.makeText(this,
                        darkMode ? "เปลี่ยนเป็นโหมดมืด (Dark Mode)" : "เปลี่ยนเป็นโหมดสว่าง (Light Mode)",
                        Toast.LENGTH_SHORT).show();
            });
        }

        btnRetryOffline.setOnClickListener(v -> connectAndLoad(true));

        btnReload.setOnClickListener(v -> {
            if ("manual".equals(currentTab)) {
                webView.loadUrl("file:///android_asset/manual.html?theme=" + (darkMode ? "dark" : "light"));
            } else if ("settings".equals(currentTab)) {
                runConnectionTest();
            } else {
                connectAndLoad(true);
            }
        });

        btnTestConnect.setOnClickListener(v -> runConnectionTest());

        btnSaveConnect.setOnClickListener(v -> {
            if (!validateAndSaveInputs()) return;
            Toast.makeText(this, "บันทึกและสลับเครื่องเซิร์ฟเวอร์แล้ว กำลังเปิดดูกล้อง...", Toast.LENGTH_SHORT).show();
            loadedServerUrl = "";
            serverReachable = false;
            bottomNav.setSelectedItemId(R.id.nav_live);
        });

        btnOpenTailscale.setOnClickListener(v -> openTailscaleVpnApp());
        if (btnVpnOffline != null) btnVpnOffline.setOnClickListener(v -> openTailscaleVpnApp());
        if (btnRefreshServers != null) btnRefreshServers.setOnClickListener(v -> {
            Toast.makeText(this, "กำลังเช็กสถานะเซิร์ฟเวอร์ทุกเครื่อง...", Toast.LENGTH_SHORT).show();
            probeAllSavedServersAsync();
        });

        btnOpenTelegram.setOnClickListener(v -> openTelegramApp(cachedTelegramUrl));

        bottomNav.setOnItemSelectedListener(item -> {
            if (syncingNavFromJs) return true;
            int id = item.getItemId();
            if (id == R.id.nav_live) {
                switchToServerTab("live");
                return true;
            } else if (id == R.id.nav_recs) {
                switchToServerTab("recs");
                return true;
            } else if (id == R.id.nav_manual) {
                currentTab = "manual";
                updateQuickServerBarVisibility();
                panelSettings.setVisibility(View.GONE);
                panelOffline.setVisibility(View.GONE);
                webView.setVisibility(View.VISIBLE);
                webView.loadUrl("file:///android_asset/manual.html?theme=" + (darkMode ? "dark" : "light"));
                return true;
            } else if (id == R.id.nav_settings) {
                currentTab = "settings";
                updateQuickServerBarVisibility();
                renderSavedServers();
                probeAllSavedServersAsync();
                webView.setVisibility(View.GONE);
                panelOffline.setVisibility(View.GONE);
                panelSettings.setVisibility(View.VISIBLE);
                return true;
            }
            return false;
        });

        // Predictable back gesture: exit fullscreen -> close viewer -> return to live tab -> exit
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (isFullscreen) {
                    applyNativeFullscreen(false);
                    webView.evaluateJavascript("if(typeof setLiveFullscreen==='function'){setLiveFullscreen(false);}", null);
                    return;
                }
                if (viewerOpen && webView.getVisibility() == View.VISIBLE) {
                    viewerOpen = false;
                    getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                    webView.evaluateJavascript("if(typeof closeViewer==='function'){closeViewer();}", null);
                    return;
                }
                if (!"live".equals(currentTab)) {
                    bottomNav.setSelectedItemId(R.id.nav_live);
                    return;
                }
                if (webView.getVisibility() == View.VISIBLE && webView.canGoBack()) {
                    webView.goBack();
                    return;
                }
                setEnabled(false);
                getOnBackPressedDispatcher().onBackPressed();
            }
        });

        updateHeader(ConnectionState.CONNECTING);
        connectAndLoad(true);
        probeAllSavedServersAsync();
        // Silent background update check 2s after launch
        mainHandler.postDelayed(() -> {
            if (!isFinishing() && !isDestroyed()) {
                checkForAppUpdate(false);
            }
        }, 2000);
    }

    private void loadInputsFromPrefs() {
        etServerName.setText(prefs.getString("server_name", "Windows (เครื่องหลัก)"));
        etLanIp.setText(prefs.getString("lan_ip", "192.168.0.8"));
        etVpnIp.setText(prefs.getString("vpn_ip", "100.96.88.17"));
        etPort.setText(prefs.getString("port", "8088"));
    }

    private void styleButton(MaterialButton b, int bg, int fg, int stroke, int strokeDp) {
        if (b == null) return;
        b.setBackgroundTintList(ColorStateList.valueOf(bg));
        b.setTextColor(fg);
        b.setIconTint(ColorStateList.valueOf(fg));
        if (strokeDp > 0) {
            b.setStrokeColor(ColorStateList.valueOf(stroke));
            b.setStrokeWidth(dp(strokeDp));
        } else {
            b.setStrokeWidth(0);
        }
    }

    private void applyNativeTheme(boolean dark, boolean pushToWeb) {
        syncingThemeSwitch = true;
        try {
            if (swDarkMode != null) swDarkMode.setChecked(dark);
        } finally {
            syncingThemeSwitch = false;
        }
        // UX/UI Pro Max Unified Theme Tokens (WCAG >= 4.5:1):
        // True Dark Mode (Midnight Slate) & True Light Mode (Crisp White/Slate) sharing ONE clean Security Blue accent
        int bgMain = Color.parseColor(dark ? "#0B1120" : "#F1F5F9");
        int bgBar = Color.parseColor(dark ? "#111827" : "#FFFFFF");
        int bgQuick = Color.parseColor(dark ? "#0F172A" : "#E2E8F0");
        int bgBarDiv = Color.parseColor(dark ? "#1F2937" : "#CBD5E1");
        int bgCard = Color.parseColor(dark ? "#162032" : "#FFFFFF");
        int bgInner = Color.parseColor(dark ? "#1E293B" : "#F8FAFC");
        int strokeCard = Color.parseColor(dark ? "#334155" : "#CBD5E1");
        int inkPrimary = Color.parseColor(dark ? "#F8FAFC" : "#0F172A");
        int inkSub = Color.parseColor(dark ? "#94A3B8" : "#475569");
        int barInk = Color.parseColor(dark ? "#F8FAFC" : "#0F172A");

        int priBtnBg = Color.parseColor("#0284C7");
        int priBtnInk = Color.parseColor("#FFFFFF");
        int secBtnBg = Color.parseColor(dark ? "#1E293B" : "#F1F5F9");
        int secBtnInk = Color.parseColor(dark ? "#E2E8F0" : "#0F172A");
        int secBtnStroke = Color.parseColor(dark ? "#334155" : "#CBD5E1");
        int topPriBg = Color.parseColor("#0284C7");
        int topPriInk = Color.parseColor("#FFFFFF");
        int topSecBg = Color.parseColor(dark ? "#1E293B" : "#F1F5F9");
        int topSecInk = Color.parseColor(dark ? "#F8FAFC" : "#0F172A");
        int topSecStroke = Color.parseColor(dark ? "#334155" : "#CBD5E1");
        int vpnBtnBg = Color.parseColor("#F59E0B");
        int vpnBtnInk = Color.parseColor("#1C1917");

        if (rootLayout != null) rootLayout.setBackgroundColor(bgMain);
        if (contentContainer != null) contentContainer.setBackgroundColor(bgMain);
        if (webView != null) webView.setBackgroundColor(bgMain);
        if (panelSettings != null) panelSettings.setBackgroundColor(bgMain);
        if (panelOffline != null) panelOffline.setBackgroundColor(bgMain);
        if (headerBar != null) headerBar.setBackgroundColor(bgBar);
        if (barQuickServers != null) barQuickServers.setBackgroundColor(bgQuick);
        if (headerDivider != null) headerDivider.setBackgroundColor(bgBarDiv);
        if (bottomNavDivider != null) bottomNavDivider.setBackgroundColor(bgBarDiv);
        if (bottomNav != null) {
            bottomNav.setBackgroundColor(bgBar);
            int[][] states = new int[][]{
                    new int[]{android.R.attr.state_checked},
                    new int[]{-android.R.attr.state_checked}
            };
            int[] navColors = new int[]{
                    Color.parseColor(dark ? "#38BDF8" : "#0284C7"),
                    Color.parseColor(dark ? "#94A3B8" : "#64748B")
            };
            ColorStateList navCsl = new ColorStateList(states, navColors);
            bottomNav.setItemIconTintList(navCsl);
            bottomNav.setItemTextColor(navCsl);
        }
        if (tvHeaderTitle != null) tvHeaderTitle.setTextColor(barInk);
        if (progressBar != null) {
            progressBar.setIndeterminateTintList(ColorStateList.valueOf(Color.parseColor(dark ? "#38BDF8" : "#0284C7")));
        }
        if (pbUpdate != null) {
            pbUpdate.setProgressTintList(ColorStateList.valueOf(priBtnBg));
        }
        if (bannerUpdate != null) {
            bannerUpdate.setBackgroundColor(Color.parseColor(dark ? "#0F2942" : "#E0F2FE"));
        }
        if (tvBannerUpdate != null) {
            tvBannerUpdate.setTextColor(Color.parseColor(dark ? "#BAE6FD" : "#0C4A6E"));
        }
        if (tvThemeDesc != null) {
            tvThemeDesc.setText(dark
                    ? "โหมดมืด (ธีมสีดำ-เทาเข้มถนอมสายตา) • ปิดสวิตช์เพื่อใช้โหมดสว่าง"
                    : "โหมดสว่าง (ธีมสีขาวสะอาดคมชัด) • เปิดสวิตช์เพื่อใช้โหมดมืด");
        }

        // Top Bar Controls (Consistent high-contrast on Dark Slate / Crisp Light White header)
        styleButton(btnScanQrTop, topPriBg, topPriInk, 0, 0);
        styleButton(btnToggleMode, topSecBg, topSecInk, topSecStroke, 1);
        styleButton(btnThemeTop, topSecBg, topSecInk, topSecStroke, 1);
        styleButton(btnReload, topSecBg, topSecInk, topSecStroke, 1);

        // Primary CTA Buttons (Consistent Security Blue in both Light & Dark)
        for (MaterialButton b : new MaterialButton[]{
                btnCheckUpdate, btnScanQrBig, btnRetryOffline, btnSaveConnect, btnScanOffline, btnBannerUpdateNow
        }) {
            styleButton(b, priBtnBg, priBtnInk, 0, 0);
        }

        // Secondary Buttons
        for (MaterialButton b : new MaterialButton[]{
                btnRefreshServers, btnOpenTelegram, btnTestConnect, btnSwitchOffline, btnForceUpdate, btnBannerDismiss
        }) {
            styleButton(b, secBtnBg, secBtnInk, secBtnStroke, 1);
        }

        // Distinct High-Contrast Warm Amber Gold VPN Buttons
        styleButton(btnOpenTailscale, vpnBtnBg, vpnBtnInk, 0, 0);
        styleButton(btnVpnOffline, vpnBtnBg, vpnBtnInk, 0, 0);

        if (btnToggleManual != null) {
            btnToggleManual.setTextColor(inkSub);
        }

        // Theme-matched Switches (Consistent Blue accent)
        int[][] swStates = new int[][]{
                new int[]{android.R.attr.state_checked},
                new int[]{-android.R.attr.state_checked}
        };
        ColorStateList swThumb = new ColorStateList(swStates, new int[]{
                Color.parseColor(dark ? "#38BDF8" : "#0284C7"),
                Color.parseColor(dark ? "#94A3B8" : "#FFFFFF")
        });
        ColorStateList swTrack = new ColorStateList(swStates, new int[]{
                Color.parseColor(dark ? "#0369A1" : "#7DD3FC"),
                Color.parseColor(dark ? "#1E293B" : "#CBD5E1")
        });
        for (MaterialSwitch sw : new MaterialSwitch[]{swDarkMode, swAutoUpdate, swAutoFailover}) {
            if (sw != null) {
                sw.setThumbTintList(swThumb);
                sw.setTrackTintList(swTrack);
                sw.setTextColor(inkPrimary);
            }
        }

        for (MaterialCardView c : new MaterialCardView[]{
                cardSavedServers, cardAutoUpdate, cardVpn, cardTheme, cardManual, cardOffline
        }) {
            if (c != null) {
                c.setCardBackgroundColor(bgCard);
                c.setStrokeColor(strokeCard);
            }
        }
        if (boxCurVer != null) setRoundedBg(boxCurVer, bgInner, strokeCard, 12);
        if (boxLatestVer != null) setRoundedBg(boxLatestVer, bgInner, strokeCard, 12);
        if (tvInstalledVerBox != null) tvInstalledVerBox.setTextColor(inkPrimary);
        if (tvLatestVerBox != null) {
            tvLatestVerBox.setTextColor(Color.parseColor(dark ? "#38BDF8" : "#0284C7"));
        }

        ColorStateList hintCsl = ColorStateList.valueOf(Color.parseColor(dark ? "#7DD3FC" : "#0369A1"));
        for (TextInputLayout til : new TextInputLayout[]{tilServerName, tilLanIp, tilVpnIp, tilPort}) {
            if (til != null) {
                til.setBoxBackgroundColor(bgInner);
                til.setBoxStrokeColor(strokeCard);
                til.setHintTextColor(hintCsl);
            }
        }
        for (EditText et : new EditText[]{etServerName, etLanIp, etVpnIp, etPort}) {
            if (et != null) et.setTextColor(inkPrimary);
        }
        rethemeTextTree(panelSettings, dark, inkPrimary, inkSub);
        rethemeTextTree(panelOffline, dark, inkPrimary, inkSub);

        // True Light Bar uses dark system icons; True Dark Bar uses light system icons
        WindowInsetsControllerCompat ctrl = WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView());
        if (ctrl != null) {
            ctrl.setAppearanceLightStatusBars(!dark);
            ctrl.setAppearanceLightNavigationBars(!dark);
        }
        getWindow().setStatusBarColor(bgBar);
        getWindow().setNavigationBarColor(bgBar);

        updateHeader(lastConnectionState);
        renderSavedServers();
        if (pushToWeb && webView != null) {
            webView.evaluateJavascript("if(typeof setThemeFromApp==='function'){setThemeFromApp('" + (dark ? "dark" : "light") + "');}", null);
        }
    }

    private void setRoundedBg(View v, int fillColor, int strokeColor, int radiusDp) {
        if (v == null) return;
        GradientDrawable gd = new GradientDrawable();
        gd.setCornerRadius(dp(radiusDp));
        gd.setColor(fillColor);
        if (strokeColor != 0) gd.setStroke(dp(1), strokeColor);
        v.setBackground(gd);
    }

    private void rethemeTextTree(View v, boolean dark, int inkPrimary, int inkSub) {
        if (v == null) return;
        if (v instanceof MaterialButton || v instanceof EditText) return;
        if (v == tvServerCount || v == tvAppVersion || v == tvInstalledVerBox || v == tvLatestVerBox
                || v == tvUpdateStatus || v == tvUpdateProgress || v == tvTestResult || v == tvOfflineUrl) {
            if (v == tvAppVersion || v == tvServerCount) {
                setRoundedBg(v, Color.parseColor(dark ? "#1E293B" : "#E0F2FE"), Color.parseColor(dark ? "#334155" : "#7DD3FC"), 10);
                ((TextView) v).setTextColor(Color.parseColor(dark ? "#7DD3FC" : "#0369A1"));
            } else if (v == tvOfflineUrl) {
                setRoundedBg(v, Color.parseColor(dark ? "#0F172A" : "#F8FAFC"), Color.parseColor(dark ? "#334155" : "#CBD5E1"), 10);
                ((TextView) v).setTextColor(Color.parseColor(dark ? "#FCD34D" : "#0369A1"));
            } else if (v == tvUpdateStatus) {
                ((TextView) v).setTextColor(inkSub);
            } else if (v == tvTestResult) {
                setRoundedBg(v, Color.parseColor(dark ? "#0F172A" : "#F8FAFC"), Color.parseColor(dark ? "#334155" : "#CBD5E1"), 10);
                ((TextView) v).setTextColor(inkSub);
            }
            return;
        }
        if (v instanceof MaterialSwitch) {
            ((MaterialSwitch) v).setTextColor(inkPrimary);
            return;
        }
        if (v instanceof TextView) {
            TextView tv = (TextView) v;
            float sp = tv.getTextSize() / getResources().getDisplayMetrics().scaledDensity;
            tv.setTextColor(sp >= 15.0f ? inkPrimary : inkSub);
            return;
        }
        if (v instanceof ViewGroup) {
            ViewGroup vg = (ViewGroup) v;
            for (int i = 0; i < vg.getChildCount(); i++) {
                rethemeTextTree(vg.getChildAt(i), dark, inkPrimary, inkSub);
            }
        }
    }

    private void updateQuickServerBarVisibility() {
        if (barQuickServers == null) return;
        List<ServerProfile> list = loadSavedServers();
        boolean show = !isFullscreen && list.size() > 1 && ("live".equals(currentTab) || "recs".equals(currentTab));
        barQuickServers.setVisibility(show ? View.VISIBLE : View.GONE);
    }

    private void applyNativeFullscreen(boolean on) {
        if (isFinishing() || isDestroyed()) return;
        isFullscreen = on;
        int vis = on ? View.GONE : View.VISIBLE;
        headerBar.setVisibility(vis);
        headerDivider.setVisibility(vis);
        updateQuickServerBarVisibility();
        if (bannerUpdate != null) {
            bannerUpdate.setVisibility((!on && updateBannerVisible) ? View.VISIBLE : View.GONE);
        }
        bottomNavDivider.setVisibility(vis);
        bottomNav.setVisibility(vis);

        WindowInsetsControllerCompat ctrl = WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView());
        if (ctrl != null) {
            if (on) {
                ctrl.setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                ctrl.hide(WindowInsetsCompat.Type.systemBars());
            } else {
                ctrl.show(WindowInsetsCompat.Type.systemBars());
            }
        }
    }

    // --- Saved Servers Persistence & Switcher UI (Linux / Windows) ---
    private List<ServerProfile> loadSavedServers() {
        List<ServerProfile> list = new ArrayList<>();
        String raw = prefs.getString(KEY_SAVED_SERVERS, "[]");
        try {
            JSONArray arr = new JSONArray(raw);
            for (int i = 0; i < arr.length(); i++) {
                ServerProfile p = ServerProfile.fromJson(arr.getJSONObject(i));
                if (!p.lanIp.isEmpty()) list.add(p);
            }
        } catch (Exception ignored) {
        }
        return list;
    }

    private void saveServerList(List<ServerProfile> list) {
        JSONArray arr = new JSONArray();
        for (ServerProfile p : list) arr.put(p.toJson());
        prefs.edit().putString(KEY_SAVED_SERVERS, arr.toString()).apply();
    }

    private void upsertSavedServer(ServerProfile profile) {
        if (profile.lanIp.isEmpty()) return;
        List<ServerProfile> list = loadSavedServers();
        boolean updated = false;
        for (ServerProfile existing : list) {
            if (existing.lanIp.equalsIgnoreCase(profile.lanIp) && existing.port.equals(profile.port)) {
                if (!profile.name.isEmpty()) existing.name = profile.name;
                if (!profile.vpnIp.isEmpty()) existing.vpnIp = profile.vpnIp;
                if (!profile.platform.isEmpty()) existing.platform = profile.platform;
                updated = true;
                break;
            }
        }
        if (!updated) {
            list.add(0, profile);
        }
        while (list.size() > 8) list.remove(list.size() - 1);
        saveServerList(list);
    }

    private void removeSavedServer(ServerProfile target) {
        List<ServerProfile> list = loadSavedServers();
        List<ServerProfile> next = new ArrayList<>();
        for (ServerProfile p : list) {
            if (!(p.lanIp.equalsIgnoreCase(target.lanIp) && p.port.equals(target.port))) {
                next.add(p);
            }
        }
        saveServerList(next);
        renderSavedServers();
    }

    private void selectSavedServer(ServerProfile p) {
        prefs.edit()
                .putString("server_name", p.name)
                .putString("server_platform", p.platform)
                .putString("lan_ip", p.lanIp)
                .putString("vpn_ip", p.vpnIp)
                .putString("port", p.port)
                .putBoolean("use_vpn", false)
                .apply();
        useVpn = false;
        loadInputsFromPrefs();
        renderSavedServers();
        loadedServerUrl = "";
        serverReachable = false;
        Toast.makeText(this, "สลับไปที่ " + p.displayTitle() + " แล้ว", Toast.LENGTH_SHORT).show();
        bottomNav.setSelectedItemId(R.id.nav_live);
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private String serverKey(ServerProfile p) {
        return (p.lanIp == null ? "" : p.lanIp.trim().toLowerCase()) + ":" + (p.port == null ? "8088" : p.port.trim());
    }

    private void probeAllSavedServersAsync() {
        List<ServerProfile> list = loadSavedServers();
        for (ServerProfile p : list) {
            final String key = serverKey(p);
            serverProbePool.execute(() -> {
                ProbeResult r = probeEndpoint("http://" + p.lanIp + ":" + p.port + "/");
                if (!r.ok && p.vpnIp != null && !p.vpnIp.isEmpty()) {
                    r = probeEndpoint("http://" + p.vpnIp + ":" + p.port + "/");
                }
                final ProbeResult finalR = r;
                serverHealthMap.put(key, new ServerLiveState(true, finalR.ok, finalR.latencyMs));
                if (finalR.ok && !finalR.platform.isEmpty() && p.platform.isEmpty()) {
                    upsertSavedServer(new ServerProfile(p.name, p.lanIp, p.vpnIp, p.port, finalR.platform));
                }
                mainHandler.post(() -> {
                    if (!isFinishing() && !isDestroyed()) {
                        renderSavedServers();
                    }
                });
            });
        }
    }

    private void openTailscaleVpnApp() {
        Intent launch = getPackageManager().getLaunchIntentForPackage("com.tailscale.ipn");
        if (launch != null) {
            startActivity(launch);
        } else {
            Toast.makeText(this, "กำลังเปิดหน้าดาวน์โหลด Tailscale VPN สำหรับดูนอกบ้าน...", Toast.LENGTH_SHORT).show();
            startActivity(new Intent(Intent.ACTION_VIEW,
                    Uri.parse("https://play.google.com/store/apps/details?id=com.tailscale.ipn")));
        }
    }

    private void renderSavedServers() {
        llSavedServers.removeAllViews();
        if (llQuickServers != null) llQuickServers.removeAllViews();
        List<ServerProfile> list = loadSavedServers();
        updateQuickServerBarVisibility();
        String curLan = prefs.getString("lan_ip", "192.168.0.8").trim();
        String curPort = prefs.getString("port", "8088").trim();
        if (tvServerCount != null) {
            tvServerCount.setText(list.size() + " เครื่อง");
        }

        // Top Always-Visible Quick Switcher Bar with LIVE Online/Offline Status
        if (llQuickServers != null) {
            TextView lblPrefix = new TextView(this);
            lblPrefix.setText("เซิร์ฟเวอร์:");
            lblPrefix.setIncludeFontPadding(true);
            lblPrefix.setTextColor(Color.parseColor(darkMode ? "#94A3B8" : "#475569"));
            lblPrefix.setTextSize(12.5f);
            lblPrefix.setTypeface(null, android.graphics.Typeface.BOLD);
            LinearLayout.LayoutParams plp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            plp.setMarginEnd(dp(8));
            lblPrefix.setLayoutParams(plp);
            llQuickServers.addView(lblPrefix);

            for (ServerProfile p : list) {
                boolean active = p.lanIp.equalsIgnoreCase(curLan) && p.port.equals(curPort);
                ServerLiveState st = serverHealthMap.get(serverKey(p));
                String statusSuffix = (st == null || !st.checked) ? " (เช็ก...)"
                        : (st.online ? " • ออนไลน์" : " • ออฟไลน์");
                String dotPrefix = (st == null || !st.checked) ? "○ " : (st.online ? "● " : "✕ ");

                MaterialButton chip = new MaterialButton(this);
                String tag = p.platform.isEmpty() ? p.displayTitle() : p.platform;
                chip.setText(dotPrefix + tag + statusSuffix);
                chip.setIncludeFontPadding(true);
                chip.setTextSize(12.5f);
                chip.setTypeface(null, android.graphics.Typeface.BOLD);
                int bgColor;
                int txtColor;
                int strokeColor;
                if (active) {
                    boolean offlineNow = st != null && st.checked && !st.online;
                    bgColor = Color.parseColor(offlineNow ? "#DC2626" : "#0284C7");
                    txtColor = Color.parseColor("#FFFFFF");
                    strokeColor = bgColor;
                } else {
                    boolean offlineNow = st != null && st.checked && !st.online;
                    bgColor = Color.parseColor(darkMode ? "#1E293B" : "#FFFFFF");
                    txtColor = Color.parseColor(offlineNow
                            ? (darkMode ? "#FCA5A5" : "#DC2626")
                            : (darkMode ? "#E2E8F0" : "#0F172A"));
                    strokeColor = Color.parseColor(offlineNow ? "#EF4444" : (darkMode ? "#334155" : "#CBD5E1"));
                }
                chip.setTextColor(txtColor);
                chip.setBackgroundTintList(ColorStateList.valueOf(bgColor));
                chip.setStrokeColor(ColorStateList.valueOf(strokeColor));
                chip.setStrokeWidth(dp(1));
                chip.setCornerRadius(dp(18));
                chip.setInsetTop(0);
                chip.setInsetBottom(0);
                chip.setMinimumWidth(0);
                chip.setMinWidth(0);
                chip.setMinHeight(dp(42));
                chip.setPadding(dp(12), dp(8), dp(12), dp(8));
                LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
                clp.setMarginEnd(dp(8));
                chip.setLayoutParams(clp);
                chip.setOnClickListener(v -> {
                    if (!active) selectSavedServer(p);
                    else connectAndLoad(true);
                });
                llQuickServers.addView(chip);
            }

            MaterialButton btnAddChip = new MaterialButton(this);
            btnAddChip.setText("+ ตั้งค่า");
            btnAddChip.setIncludeFontPadding(true);
            btnAddChip.setTextSize(12.5f);
            btnAddChip.setTextColor(Color.parseColor(darkMode ? "#E2E8F0" : "#0F172A"));
            btnAddChip.setBackgroundTintList(ColorStateList.valueOf(Color.parseColor(darkMode ? "#1E293B" : "#FFFFFF")));
            btnAddChip.setStrokeColor(ColorStateList.valueOf(Color.parseColor(darkMode ? "#334155" : "#CBD5E1")));
            btnAddChip.setStrokeWidth(dp(1));
            btnAddChip.setCornerRadius(dp(18));
            btnAddChip.setInsetTop(0);
            btnAddChip.setInsetBottom(0);
            btnAddChip.setMinimumWidth(0);
            btnAddChip.setMinWidth(0);
            btnAddChip.setMinHeight(dp(42));
            btnAddChip.setPadding(dp(12), dp(8), dp(12), dp(8));
            btnAddChip.setLayoutParams(new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT));
            btnAddChip.setOnClickListener(v -> bottomNav.setSelectedItemId(R.id.nav_settings));
            llQuickServers.addView(btnAddChip);
        }

        if (list.isEmpty()) {
            TextView empty = new TextView(this);
            empty.setText("ยังไม่มีประวัติเครื่องเซิร์ฟเวอร์ — สแกน QR หรือบันทึกด้านล่างเพื่อเก็บรายการไว้สลับใช้งาน");
            empty.setIncludeFontPadding(true);
            empty.setTextColor(Color.parseColor(darkMode ? "#94A3B8" : "#475569"));
            empty.setTextSize(13.5f);
            llSavedServers.addView(empty);
            return;
        }

        for (ServerProfile p : list) {
            boolean active = p.lanIp.equalsIgnoreCase(curLan) && p.port.equals(curPort);
            ServerLiveState st = serverHealthMap.get(serverKey(p));

            LinearLayout row = new LinearLayout(this);
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setPadding(dp(14), dp(13), dp(12), dp(13));
            LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            rlp.bottomMargin = dp(10);
            row.setLayoutParams(rlp);

            GradientDrawable bg = new GradientDrawable();
            bg.setCornerRadius(dp(16));
            bg.setColor(Color.parseColor(active ? (darkMode ? "#0F2942" : "#E0F2FE") : (darkMode ? "#1E293B" : "#F8FAFC")));
            bg.setStroke(dp(active ? 2 : 1), Color.parseColor(active
                    ? (darkMode ? "#38BDF8" : "#0284C7")
                    : (darkMode ? "#334155" : "#CBD5E1")));
            row.setBackground(bg);

            LinearLayout info = new LinearLayout(this);
            info.setOrientation(LinearLayout.VERTICAL);
            LinearLayout.LayoutParams ilp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
            info.setLayoutParams(ilp);

            String osTag = p.platform.isEmpty() ? "" : ("[" + p.platform.toUpperCase() + "] ");
            TextView tvTitle = new TextView(this);
            tvTitle.setText(osTag + p.displayTitle());
            tvTitle.setIncludeFontPadding(true);
            tvTitle.setTextColor(Color.parseColor(active ? (darkMode ? "#7DD3FC" : "#0369A1") : (darkMode ? "#F8FAFC" : "#0F172A")));
            tvTitle.setTextSize(15.5f);
            tvTitle.setTypeface(null, android.graphics.Typeface.BOLD);
            info.addView(tvTitle);

            TextView tvSub = new TextView(this);
            String sub = "Wi-Fi: " + p.lanIp + ":" + p.port + (p.vpnIp.isEmpty() ? "" : "  •  VPN: " + p.vpnIp);
            tvSub.setText(sub);
            tvSub.setIncludeFontPadding(true);
            tvSub.setTextColor(Color.parseColor(darkMode ? "#94A3B8" : "#475569"));
            tvSub.setTextSize(12.5f);
            tvSub.setPadding(0, dp(3), 0, 0);
            info.addView(tvSub);

            // Live Online / Offline Status Line (Always visible on every server)
            TextView tvLive = new TextView(this);
            tvLive.setIncludeFontPadding(true);
            tvLive.setTextSize(12.5f);
            tvLive.setTypeface(null, android.graphics.Typeface.BOLD);
            tvLive.setPadding(0, dp(4), 0, 0);
            if (st == null || !st.checked) {
                tvLive.setText("● กำลังเช็กสถานะ..." + (active ? "  • ใช้งานอยู่" : ""));
                tvLive.setTextColor(Color.parseColor(darkMode ? "#FDE047" : "#B45309"));
            } else if (st.online) {
                String msTxt = st.latencyMs > 0 ? (" (" + st.latencyMs + " ms)") : "";
                tvLive.setText("● ออนไลน์" + msTxt + (active ? "  • กำลังใช้งาน" : ""));
                tvLive.setTextColor(Color.parseColor(darkMode ? "#4ADE80" : "#15803D"));
            } else {
                tvLive.setText("● ออฟไลน์ (ปิดเครื่องหรือคนละวงเน็ต)" + (active ? "  • เลือกอยู่" : ""));
                tvLive.setTextColor(Color.parseColor(darkMode ? "#F87171" : "#DC2626"));
            }
            info.addView(tvLive);

            row.addView(info);

            if (!active) {
                MaterialButton btnUse = new MaterialButton(this);
                btnUse.setText("สลับเลย");
                btnUse.setIncludeFontPadding(true);
                btnUse.setTextColor(Color.parseColor("#FFFFFF"));
                btnUse.setBackgroundTintList(ColorStateList.valueOf(Color.parseColor("#0284C7")));
                btnUse.setCornerRadius(dp(12));
                btnUse.setTextSize(13f);
                btnUse.setTypeface(null, android.graphics.Typeface.BOLD);
                btnUse.setInsetTop(0);
                btnUse.setInsetBottom(0);
                btnUse.setMinimumWidth(0);
                btnUse.setMinWidth(0);
                btnUse.setMinHeight(dp(44));
                btnUse.setPadding(dp(14), dp(8), dp(14), dp(8));
                LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
                blp.setMarginStart(dp(8));
                btnUse.setLayoutParams(blp);
                btnUse.setOnClickListener(v -> selectSavedServer(p));
                row.addView(btnUse);
            }

            if (list.size() > 1) {
                MaterialButton btnDel = new MaterialButton(this);
                btnDel.setText("ลบ");
                btnDel.setIncludeFontPadding(true);
                btnDel.setTextColor(Color.parseColor(darkMode ? "#FCA5A5" : "#B91C1C"));
                btnDel.setBackgroundTintList(ColorStateList.valueOf(Color.parseColor(darkMode ? "#2A1215" : "#FEE2E2")));
                btnDel.setCornerRadius(dp(12));
                btnDel.setTextSize(12.5f);
                btnDel.setInsetTop(0);
                btnDel.setInsetBottom(0);
                btnDel.setMinimumWidth(0);
                btnDel.setMinWidth(0);
                btnDel.setMinHeight(dp(44));
                btnDel.setPadding(dp(12), dp(8), dp(12), dp(8));
                LinearLayout.LayoutParams dlp = new LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
                dlp.setMarginStart(dp(6));
                btnDel.setLayoutParams(dlp);
                btnDel.setOnClickListener(v -> removeSavedServer(p));
                row.addView(btnDel);
            }

            row.setOnClickListener(v -> {
                if (!active) selectSavedServer(p);
                else bottomNav.setSelectedItemId(R.id.nav_live);
            });

            llSavedServers.addView(row);
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void configureWebView() {
        webView.setBackgroundColor(Color.parseColor(darkMode ? "#0B1120" : "#F1F5F9"));
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setMediaPlaybackRequiresUserGesture(false);
        ws.setLoadWithOverviewMode(true);
        ws.setUseWideViewPort(true);
        ws.setBuiltInZoomControls(true);
        ws.setDisplayZoomControls(false);
        ws.setCacheMode(WebSettings.LOAD_DEFAULT);

        webView.addJavascriptInterface(new AndroidBridge(), "AndroidBridge");
        webView.setWebChromeClient(new WebChromeClient());
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageStarted(WebView view, String url, Bitmap favicon) {
                super.onPageStarted(view, url, favicon);
                progressBar.setVisibility(View.VISIBLE);
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                progressBar.setVisibility(View.GONE);
                if (url != null && url.startsWith("http")) {
                    serverReachable = true;
                    panelOffline.setVisibility(View.GONE);
                    if (!"settings".equals(currentTab) && !"manual".equals(currentTab)) {
                        webView.setVisibility(View.VISIBLE);
                    }
                    syncWebTab();
                    webView.evaluateJavascript("if(typeof setThemeFromApp==='function'){setThemeFromApp('" + (darkMode ? "dark" : "light") + "');}", null);
                    updateHeader(ConnectionState.ONLINE);
                } else if (url != null && url.startsWith("file:///android_asset/manual.html")) {
                    webView.evaluateJavascript("if(typeof setThemeFromApp==='function'){setThemeFromApp('" + (darkMode ? "dark" : "light") + "');}", null);
                }
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request != null && request.isForMainFrame()) {
                    progressBar.setVisibility(View.GONE);
                    String url = request.getUrl() != null ? request.getUrl().toString() : getActiveBaseUrl();
                    if (url.startsWith("http")) {
                        serverReachable = false;
                        loadedServerUrl = "";
                        showOfflinePanel(getActiveBaseUrl());
                    }
                }
            }

            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                loadedServerUrl = "";
                serverReachable = false;
                Toast.makeText(MainActivity.this, "กำลังกู้คืนหน้าแสดงผลกล้องอัตโนมัติ...", Toast.LENGTH_SHORT).show();
                mainHandler.postDelayed(() -> {
                    if (!isFinishing() && !isDestroyed()) {
                        recreate();
                    }
                }, 400);
                return true;
            }
        });
    }

    private void switchToServerTab(String targetTab) {
        currentTab = targetTab;
        updateQuickServerBarVisibility();
        panelSettings.setVisibility(View.GONE);
        String activeBase = getActiveBaseUrl();
        if (serverReachable && activeBase.equals(loadedServerUrl)
                && webView.getUrl() != null && webView.getUrl().startsWith(activeBase)) {
            panelOffline.setVisibility(View.GONE);
            webView.setVisibility(View.VISIBLE);
            syncWebTab();
            return;
        }
        connectAndLoad(false);
    }

    private void syncWebTab() {
        if ("recs".equals(currentTab)) {
            webView.evaluateJavascript("if(typeof showTab==='function'){showTab('Recs');}", null);
        } else if ("live".equals(currentTab)) {
            webView.evaluateJavascript("if(typeof showTab==='function'){showTab('Cams');}", null);
        }
    }

    private void toggleNetworkMode() {
        String vpnIp = prefs.getString("vpn_ip", "100.96.88.17").trim();
        if (!useVpn && vpnIp.isEmpty()) {
            Toast.makeText(this, "กรุณาสแกน QR หรือใส่ IP นอกบ้าน (Tailscale) ก่อนครับ", Toast.LENGTH_LONG).show();
            bottomNav.setSelectedItemId(R.id.nav_settings);
            return;
        }
        useVpn = !useVpn;
        prefs.edit().putBoolean("use_vpn", useVpn).apply();
        loadedServerUrl = "";
        serverReachable = false;
        updateHeader(ConnectionState.CONNECTING);
        if (!"manual".equals(currentTab) && !"settings".equals(currentTab)) {
            connectAndLoad(true);
        }
    }

    private boolean validateAndSaveInputs() {
        tilLanIp.setError(null);
        tilVpnIp.setError(null);
        tilPort.setError(null);

        String name = etServerName.getText().toString().trim();
        String lan = etLanIp.getText().toString().trim();
        String vpn = etVpnIp.getText().toString().trim();
        String portStr = etPort.getText().toString().trim();
        boolean valid = true;

        if (lan.isEmpty()) {
            tilLanIp.setError("กรุณาใส่ IP เครื่องคอมในบ้าน เช่น 192.168.0.8");
            valid = false;
        } else if (!isValidHost(lan)) {
            tilLanIp.setError("รูปแบบ IP ไม่ถูกต้อง (ตัวอย่าง: 192.168.0.8)");
            valid = false;
        }

        if (!vpn.isEmpty() && !isValidHost(vpn)) {
            tilVpnIp.setError("รูปแบบ IP Tailscale ไม่ถูกต้อง (ตัวอย่าง: 100.x.x.x)");
            valid = false;
        }

        if (portStr.isEmpty()) portStr = "8088";
        try {
            int p = Integer.parseInt(portStr);
            if (p < 1 || p > 65535) {
                tilPort.setError("พอร์ตต้องอยู่ระหว่าง 1 - 65535");
                valid = false;
            }
        } catch (NumberFormatException ex) {
            tilPort.setError("กรุณาใส่ตัวเลขพอร์ต เช่น 8088");
            valid = false;
        }

        if (!valid) return false;

        prefs.edit()
                .putString("server_name", name)
                .putString("lan_ip", lan)
                .putString("vpn_ip", vpn)
                .putString("port", portStr)
                .putBoolean("auto_failover", swAutoFailover.isChecked())
                .apply();
        upsertSavedServer(new ServerProfile(name, lan, vpn, portStr, ""));
        renderSavedServers();
        return true;
    }

    private boolean isValidHost(String host) {
        return host.matches("^[A-Za-z0-9.-]{3,120}$") && !host.contains(" ");
    }

    private static final class ProbeResult {
        final boolean ok;
        final long latencyMs;
        final String summary;
        final String platform;
        final String hostname;
        final String detectedLan;
        final String detectedVpn;
        final String telegramUrl;

        ProbeResult(boolean ok, long latencyMs, String summary, String platform, String hostname, String detectedLan, String detectedVpn, String telegramUrl) {
            this.ok = ok;
            this.latencyMs = latencyMs;
            this.summary = summary;
            this.platform = platform;
            this.hostname = hostname;
            this.detectedLan = detectedLan;
            this.detectedVpn = detectedVpn;
            this.telegramUrl = telegramUrl;
        }
    }

    private ProbeResult probeEndpoint(String baseUrl) {
        long t0 = System.currentTimeMillis();
        for (String path : new String[]{"api/health", "api/status"}) {
            HttpURLConnection conn = null;
            try {
                URL url = new URL(baseUrl + path);
                conn = (HttpURLConnection) url.openConnection();
                conn.setConnectTimeout(PROBE_TIMEOUT_MS);
                conn.setReadTimeout(PROBE_TIMEOUT_MS);
                conn.setRequestMethod("GET");
                int code = conn.getResponseCode();
                long elapsed = Math.max(1, System.currentTimeMillis() - t0);
                if (code == 200) {
                    StringBuilder sb = new StringBuilder();
                    try (BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream()))) {
                        String line;
                        while ((line = br.readLine()) != null) sb.append(line);
                    }
                    String summary = "";
                    String platform = "";
                    String hostname = "";
                    String dLan = "";
                    String dVpn = "";
                    String tgUrl = "";
                    try {
                        JSONObject obj = new JSONObject(sb.toString());
                        platform = obj.optString("platform", "");
                        hostname = obj.optString("hostname", "");
                        dLan = obj.optString("lan_ip", "");
                        dVpn = obj.optString("tailscale_ip", "");
                        tgUrl = obj.optString("telegram_url", "");
                        if (obj.has("version")) {
                            summary = (platform.isEmpty() ? "เซิร์ฟเวอร์" : platform) + " v" + obj.optString("version");
                        } else if (obj.has("online_count")) {
                            summary = "กล้องออนไลน์ " + obj.optInt("online_count") + " ตัว";
                        }
                    } catch (Exception ignored) {
                    }
                    return new ProbeResult(true, elapsed, summary, platform, hostname, dLan, dVpn, tgUrl);
                }
            } catch (Exception ignored) {
            } finally {
                if (conn != null) conn.disconnect();
            }
        }
        return new ProbeResult(false, -1, "", "", "", "", "", "");
    }

    private void recordServerMetadata(ProbeResult res) {
        if (!res.ok) return;
        String curLan = prefs.getString("lan_ip", "").trim();
        String curVpn = prefs.getString("vpn_ip", "").trim();
        String curPort = prefs.getString("port", "8088").trim();
        String curName = prefs.getString("server_name", "").trim();
        if (curName.isEmpty() && !res.platform.isEmpty()) {
            curName = res.hostname.isEmpty() ? ("เครื่อง " + res.platform) : (res.platform + " (" + res.hostname + ")");
            prefs.edit().putString("server_name", curName).putString("server_platform", res.platform).apply();
        } else if (!res.platform.isEmpty()) {
            prefs.edit().putString("server_platform", res.platform).apply();
        }
        if (curVpn.isEmpty() && !res.detectedVpn.isEmpty()) {
            curVpn = res.detectedVpn;
            prefs.edit().putString("vpn_ip", curVpn).apply();
        }
        if (res.telegramUrl != null && !res.telegramUrl.isEmpty()) {
            cachedTelegramUrl = res.telegramUrl;
            prefs.edit().putString("telegram_url", cachedTelegramUrl).apply();
        }
        upsertSavedServer(new ServerProfile(curName, curLan, curVpn, curPort, res.platform));
        loadInputsFromPrefs();
        renderSavedServers();
    }

    private void connectAndLoad(boolean forceReload) {
        final int seq = connectSeq.incrementAndGet();
        final String primaryUrl = getActiveBaseUrl();
        final String fallbackUrl = getAlternateBaseUrl();
        final boolean canFailover = autoFailover && !fallbackUrl.isEmpty() && !fallbackUrl.equals(primaryUrl);

        progressBar.setVisibility(View.VISIBLE);
        updateHeader(ConnectionState.CONNECTING);

        ioPool.execute(() -> {
            ProbeResult primary = probeEndpoint(primaryUrl);
            if (seq != connectSeq.get()) return;

            if (primary.ok) {
                lastLatencyMs = primary.latencyMs;
                mainHandler.post(() -> {
                    if (isFinishing() || isDestroyed() || seq != connectSeq.get()) return;
                    recordServerMetadata(primary);
                    loadReadyServer(primaryUrl, forceReload);
                });
                return;
            }

            if (canFailover) {
                ProbeResult alt = probeEndpoint(fallbackUrl);
                if (seq != connectSeq.get()) return;
                if (alt.ok) {
                    useVpn = !useVpn;
                    prefs.edit().putBoolean("use_vpn", useVpn).apply();
                    lastLatencyMs = alt.latencyMs;
                    mainHandler.post(() -> {
                        if (isFinishing() || isDestroyed() || seq != connectSeq.get()) return;
                        recordServerMetadata(alt);
                        Toast.makeText(this,
                                useVpn ? "สลับเป็นโหมดนอกบ้าน (VPN) ให้อัตโนมัติแล้ว"
                                       : "กลับมาใช้โหมดในบ้าน (Wi-Fi) อัตโนมัติแล้ว",
                                Toast.LENGTH_SHORT).show();
                        loadReadyServer(fallbackUrl, true);
                    });
                    return;
                }
            }

            lastLatencyMs = -1;
            mainHandler.post(() -> {
                if (isFinishing() || isDestroyed() || seq != connectSeq.get()) return;
                progressBar.setVisibility(View.GONE);
                serverReachable = false;
                loadedServerUrl = "";
                showOfflinePanel(primaryUrl);
            });
        });
    }

    private void loadReadyServer(String baseUrl, boolean forceReload) {
        serverReachable = true;
        panelOffline.setVisibility(View.GONE);
        if (!"settings".equals(currentTab) && !"manual".equals(currentTab)) {
            webView.setVisibility(View.VISIBLE);
        }
        updateHeader(ConnectionState.ONLINE);
        if (forceReload || !baseUrl.equals(loadedServerUrl)
                || webView.getUrl() == null || !webView.getUrl().startsWith(baseUrl)) {
            loadedServerUrl = baseUrl;
            webView.loadUrl(baseUrl + "?app=1&theme=" + (darkMode ? "dark" : "light"));
        } else {
            progressBar.setVisibility(View.GONE);
            syncWebTab();
            webView.evaluateJavascript("if(typeof loadStatus==='function'){loadStatus(true);}", null);
        }
    }

    private void runConnectionTest() {
        if (!validateAndSaveInputs()) return;
        final String targetUrl = getActiveBaseUrl();
        tvTestResult.setVisibility(View.VISIBLE);
        tvTestResult.setTextColor(Color.parseColor(darkMode ? "#FCD34D" : "#0369A1"));
        tvTestResult.setText("กำลังทดสอบการเชื่อมต่อ " + targetUrl + " ...");
        progressBar.setVisibility(View.VISIBLE);

        ioPool.execute(() -> {
            ProbeResult res = probeEndpoint(targetUrl);
            mainHandler.post(() -> {
                if (isFinishing() || isDestroyed()) return;
                progressBar.setVisibility(View.GONE);
                if (res.ok) {
                    lastLatencyMs = res.latencyMs;
                    recordServerMetadata(res);
                    updateHeader(ConnectionState.ONLINE);
                    tvTestResult.setTextColor(Color.parseColor(darkMode ? "#4ADE80" : "#15803D"));
                    String extra = res.summary.isEmpty() ? "" : " • " + res.summary;
                    tvTestResult.setText("เชื่อมต่อสำเร็จ (" + res.latencyMs + " ms" + extra + ")");
                } else {
                    updateHeader(ConnectionState.OFFLINE);
                    tvTestResult.setTextColor(Color.parseColor(darkMode ? "#F87171" : "#DC2626"));
                    tvTestResult.setText("เชื่อมต่อไม่ได้ที่ " + targetUrl
                            + " — เช็กว่าคอมเปิดโปรแกรมอยู่และเปิดพอร์ต Firewall 8088 แล้ว");
                }
            });
        });
    }

    private void showOfflinePanel(String triedUrl) {
        updateHeader(ConnectionState.OFFLINE);
        tvOfflineUrl.setText(triedUrl);
        if (!"settings".equals(currentTab) && !"manual".equals(currentTab)) {
            webView.setVisibility(View.GONE);
            panelOffline.setVisibility(View.VISIBLE);
        }
    }

    private void startQrScan() {
        ScanOptions opts = new ScanOptions();
        opts.setDesiredBarcodeFormats(ScanOptions.QR_CODE);
        opts.setPrompt("ส่อง QR Code ด้านขวาในหน้าต่าง 'เปิดดูบนมือถือ' บนคอม");
        opts.setBeepEnabled(true);
        opts.setOrientationLocked(false);
        qrLauncher.launch(opts);
    }

    private void applyScannedQr(String raw) {
        try {
            Uri uri = Uri.parse(raw);
            String lan = uri.getQueryParameter("lan");
            String vpn = uri.getQueryParameter("vpn");
            String port = uri.getQueryParameter("port");

            if (lan == null || lan.isEmpty()) {
                lan = uri.getHost();
            }
            if (port == null || port.isEmpty()) {
                int p = uri.getPort();
                port = (p > 0) ? String.valueOf(p) : "8088";
            }
            if (lan == null || lan.isEmpty()) {
                Toast.makeText(this, "QR Code นี้ไม่ใช่ลิงก์ของ CCTV Monitor ครับ", Toast.LENGTH_LONG).show();
                return;
            }
            SharedPreferences.Editor ed = prefs.edit()
                    .putString("server_name", "")
                    .putString("server_platform", "")
                    .putString("lan_ip", lan)
                    .putString("port", port)
                    .putBoolean("use_vpn", false);
            ed.putString("vpn_ip", (vpn != null && !vpn.isEmpty()) ? vpn : "");
            ed.apply();

            upsertSavedServer(new ServerProfile("", lan, (vpn != null ? vpn : ""), port, ""));

            useVpn = false;
            loadInputsFromPrefs();
            renderSavedServers();

            loadedServerUrl = "";
            serverReachable = false;
            Toast.makeText(this, "ซิงก์สำเร็จ! (" + lan + ":" + port + ")", Toast.LENGTH_SHORT).show();
            currentTab = "live";
            panelSettings.setVisibility(View.GONE);
            panelOffline.setVisibility(View.GONE);
            webView.setVisibility(View.VISIBLE);
            bottomNav.setSelectedItemId(R.id.nav_live);
            connectAndLoad(true);
        } catch (Exception ex) {
            Toast.makeText(this, "อ่าน QR Code ไม่สำเร็จ: " + ex.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    private String getActiveBaseUrl() {
        String ip = useVpn
                ? prefs.getString("vpn_ip", "100.96.88.17").trim()
                : prefs.getString("lan_ip", "192.168.0.8").trim();
        if (ip.isEmpty()) ip = prefs.getString("lan_ip", "192.168.0.8").trim();
        String port = prefs.getString("port", "8088").trim();
        if (port.isEmpty()) port = "8088";
        return "http://" + ip + ":" + port + "/";
    }

    private String getAlternateBaseUrl() {
        String ip = useVpn
                ? prefs.getString("lan_ip", "192.168.0.8").trim()
                : prefs.getString("vpn_ip", "100.96.88.17").trim();
        if (ip.isEmpty()) return "";
        String port = prefs.getString("port", "8088").trim();
        if (port.isEmpty()) port = "8088";
        return "http://" + ip + ":" + port + "/";
    }

    private enum ConnectionState { CONNECTING, ONLINE, OFFLINE }

    private void updateHeader(ConnectionState state) {
        lastConnectionState = state;
        String host = getActiveBaseUrl().replace("http://", "").replace("/", "");
        String modeLabel = useVpn ? "VPN" : "Wi-Fi";
        String pingTxt = (state == ConnectionState.ONLINE && lastLatencyMs > 0) ? (" • " + lastLatencyMs + " ms") : "";

        if (state == ConnectionState.ONLINE) {
            tvModeStatus.setText(modeLabel + " • " + host + pingTxt);
            tvModeStatus.setTextColor(Color.parseColor(darkMode ? "#86EFAC" : "#15803D"));
            viewStatusDot.setBackgroundTintList(ColorStateList.valueOf(Color.parseColor(darkMode ? "#22C55E" : "#16A34A")));
        } else if (state == ConnectionState.CONNECTING) {
            tvModeStatus.setText("กำลังเชื่อมต่อ " + modeLabel + " • " + host);
            tvModeStatus.setTextColor(Color.parseColor(darkMode ? "#FDE047" : "#B45309"));
            viewStatusDot.setBackgroundTintList(ColorStateList.valueOf(Color.parseColor(darkMode ? "#FACC15" : "#D97706")));
        } else {
            tvModeStatus.setText("ออฟไลน์ • " + host);
            tvModeStatus.setTextColor(Color.parseColor(darkMode ? "#FCA5A5" : "#DC2626"));
            viewStatusDot.setBackgroundTintList(ColorStateList.valueOf(Color.parseColor(darkMode ? "#EF4444" : "#DC2626")));
        }

        btnToggleMode.setText(useVpn ? "Wi-Fi" : "VPN");
    }

    @Override
    protected void onPause() {
        super.onPause();
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (isFullscreen) {
            applyNativeFullscreen(false);
        }
        if (webView != null) {
            if (viewerOpen) {
                viewerOpen = false;
                webView.evaluateJavascript("if(typeof closeViewer==='function'){closeViewer();}", null);
            }
            webView.onPause();
        }
    }

    // --- In-App Auto-Update Engine (GitHub Releases + PC Server Fallback) ---
    private String getInstalledVersionName() {
        try {
            PackageInfo pi = getPackageManager().getPackageInfo(getPackageName(), 0);
            if (pi != null && pi.versionName != null && !pi.versionName.trim().isEmpty()) {
                return pi.versionName.trim();
            }
        } catch (Exception ignored) {
        }
        return "1.7.0";
    }

    private void openTelegramApp(String botUrl) {
        String target = (botUrl != null && !botUrl.trim().isEmpty()) ? botUrl.trim() : cachedTelegramUrl;
        String[] tgPackages = new String[]{
                "org.telegram.messenger",
                "org.telegram.messenger.web",
                "org.thunderdog.challegram"
        };
        String installedPkg = null;
        for (String pkg : tgPackages) {
            if (getPackageManager().getLaunchIntentForPackage(pkg) != null) {
                installedPkg = pkg;
                break;
            }
        }
        try {
            if (target != null && (target.startsWith("https://t.me/") || target.startsWith("tg://"))) {
                Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(target));
                if (installedPkg != null) {
                    intent.setPackage(installedPkg);
                }
                startActivity(intent);
                return;
            }
            if (installedPkg != null) {
                Intent launch = getPackageManager().getLaunchIntentForPackage(installedPkg);
                if (launch != null) {
                    startActivity(launch);
                    return;
                }
            }
            Toast.makeText(this, "กำลังเปิดหน้าดาวน์โหลดแอป Telegram...", Toast.LENGTH_SHORT).show();
            startActivity(new Intent(Intent.ACTION_VIEW,
                    Uri.parse("https://play.google.com/store/apps/details?id=org.telegram.messenger")));
        } catch (Exception ex) {
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(
                        (target != null && target.startsWith("http")) ? target : "https://t.me/")));
            } catch (Exception ignored) {
                Toast.makeText(this, "ไม่สามารถเปิดแอป Telegram ได้", Toast.LENGTH_SHORT).show();
            }
        }
    }

    private static int compareVersions(String a, String b) {
        if (a == null) a = "";
        if (b == null) b = "";
        String[] pa = a.replaceFirst("^[vV]", "").split("[^0-9]+");
        String[] pb = b.replaceFirst("^[vV]", "").split("[^0-9]+");
        int n = Math.max(pa.length, pb.length);
        for (int i = 0; i < n; i++) {
            int va = 0;
            int vb = 0;
            try { if (i < pa.length && !pa[i].isEmpty()) va = Integer.parseInt(pa[i]); } catch (Exception ignored) {}
            try { if (i < pb.length && !pb[i].isEmpty()) vb = Integer.parseInt(pb[i]); } catch (Exception ignored) {}
            if (va != vb) return Integer.compare(va, vb);
        }
        return 0;
    }

    private static final class UpdateInfo {
        final boolean ok;
        final String version;
        final String apkUrl;
        final String sourceLabel;
        final String notes;

        UpdateInfo(boolean ok, String version, String apkUrl, String sourceLabel, String notes) {
            this.ok = ok;
            this.version = version;
            this.apkUrl = apkUrl;
            this.sourceLabel = sourceLabel;
            this.notes = notes == null ? "" : notes;
        }
    }

    private void showCustomUpdateDialog(String targetVer, String apkUrl, String notes, String sourceLabel) {
        if (isFinishing() || isDestroyed()) return;
        if (customUpdateDialog != null && customUpdateDialog.isShowing()) {
            try { customUpdateDialog.dismiss(); } catch (Exception ignored) {}
        }
        String installed = getInstalledVersionName();
        boolean isNewer = compareVersions(targetVer, installed) > 0;
        int bgCard = Color.parseColor(darkMode ? "#162032" : "#FFFFFF");
        int bgBox = Color.parseColor(darkMode ? "#1E293B" : "#F8FAFC");
        int strokeCol = Color.parseColor(darkMode ? "#334155" : "#CBD5E1");
        int inkPri = Color.parseColor(darkMode ? "#F8FAFC" : "#0F172A");
        int inkSub = Color.parseColor(darkMode ? "#94A3B8" : "#475569");
        int priBg = Color.parseColor("#0284C7");
        int priFg = Color.parseColor("#FFFFFF");
        int secBg = Color.parseColor(darkMode ? "#1E293B" : "#F1F5F9");
        int secFg = Color.parseColor(darkMode ? "#E2E8F0" : "#0F172A");

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(20), dp(20), dp(20), dp(18));
        setRoundedBg(root, bgCard, strokeCol, 20);

        TextView tvTitle = new TextView(this);
        tvTitle.setText(isNewer ? "พบเวอร์ชันใหม่พร้อมอัปเดต!" : "อัปเดตแอป CCTV บ้าน");
        tvTitle.setIncludeFontPadding(true);
        tvTitle.setTextColor(inkPri);
        tvTitle.setTextSize(18f);
        tvTitle.setTypeface(null, android.graphics.Typeface.BOLD);
        root.addView(tvTitle);

        LinearLayout verRow = new LinearLayout(this);
        verRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams vrlp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        vrlp.topMargin = dp(12);
        verRow.setLayoutParams(vrlp);
        verRow.setPadding(dp(12), dp(10), dp(12), dp(10));
        setRoundedBg(verRow, bgBox, strokeCol, 12);

        TextView tvVerInfo = new TextView(this);
        tvVerInfo.setText("ปัจจุบัน: v" + installed + "   →   ล่าสุด: v" + targetVer);
        tvVerInfo.setIncludeFontPadding(true);
        tvVerInfo.setTextColor(Color.parseColor(darkMode ? "#38BDF8" : "#0284C7"));
        tvVerInfo.setTextSize(14.5f);
        tvVerInfo.setTypeface(null, android.graphics.Typeface.BOLD);
        verRow.addView(tvVerInfo);
        root.addView(verRow);

        String cleanNotes = (notes == null || notes.trim().isEmpty())
                ? "• อัปเดตฟีเจอร์ล่าสุดและปรับปรุงความเสถียร\n• ค่าเซิร์ฟเวอร์และกล้องที่บันทึกไว้ยังคงอยู่ครบทั้งหมด\n• ไม่ต้องสแกน QR Code ใหม่"
                : notes.replace("##", "").replace("**", "").trim();
        if (cleanNotes.length() > 380) cleanNotes = cleanNotes.substring(0, 380) + "...";

        TextView tvNotes = new TextView(this);
        tvNotes.setText(cleanNotes);
        tvNotes.setIncludeFontPadding(true);
        tvNotes.setTextColor(inkSub);
        tvNotes.setTextSize(13f);
        tvNotes.setLineSpacing(dp(3), 1f);
        LinearLayout.LayoutParams nlp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        nlp.topMargin = dp(12);
        tvNotes.setLayoutParams(nlp);
        root.addView(tvNotes);

        dlgPbUpdate = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        dlgPbUpdate.setMax(100);
        dlgPbUpdate.setProgress(0);
        dlgPbUpdate.setProgressTintList(ColorStateList.valueOf(priBg));
        dlgPbUpdate.setVisibility(View.GONE);
        LinearLayout.LayoutParams pblp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(8));
        pblp.topMargin = dp(14);
        dlgPbUpdate.setLayoutParams(pblp);
        root.addView(dlgPbUpdate);

        dlgTvProgress = new TextView(this);
        dlgTvProgress.setIncludeFontPadding(true);
        dlgTvProgress.setTextColor(Color.parseColor(darkMode ? "#FCD34D" : "#0369A1"));
        dlgTvProgress.setTextSize(12.5f);
        dlgTvProgress.setVisibility(View.GONE);
        LinearLayout.LayoutParams plp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        plp.topMargin = dp(6);
        dlgTvProgress.setLayoutParams(plp);
        root.addView(dlgTvProgress);

        LinearLayout btnRow = new LinearLayout(this);
        btnRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams brlp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        brlp.topMargin = dp(16);
        btnRow.setLayoutParams(brlp);

        MaterialButton btnLater = new MaterialButton(this);
        btnLater.setText("ไว้ทีหลัง");
        btnLater.setIncludeFontPadding(true);
        btnLater.setCornerRadius(dp(12));
        btnLater.setMinHeight(dp(48));
        btnLater.setTextSize(13.5f);
        btnLater.setTypeface(null, android.graphics.Typeface.BOLD);
        styleButton(btnLater, secBg, secFg, strokeCol, 1);
        LinearLayout.LayoutParams llp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        llp.setMarginEnd(dp(8));
        btnLater.setLayoutParams(llp);

        dlgBtnNow = new MaterialButton(this);
        dlgBtnNow.setText(isNewer ? ("อัปเดตเป็น v" + targetVer) : "ดาวน์โหลดติดตั้งทับ");
        dlgBtnNow.setIncludeFontPadding(true);
        dlgBtnNow.setCornerRadius(dp(12));
        dlgBtnNow.setMinHeight(dp(48));
        dlgBtnNow.setTextSize(13.5f);
        dlgBtnNow.setTypeface(null, android.graphics.Typeface.BOLD);
        styleButton(dlgBtnNow, priBg, priFg, 0, 0);
        LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.4f);
        dlgBtnNow.setLayoutParams(rlp);

        btnRow.addView(btnLater);
        btnRow.addView(dlgBtnNow);
        root.addView(btnRow);

        AlertDialog dialog = new AlertDialog.Builder(this).setView(root).create();
        if (dialog.getWindow() != null) {
            dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);
        }
        btnLater.setOnClickListener(v -> dialog.dismiss());
        dlgBtnNow.setOnClickListener(v -> startApkDownloadAndInstall(apkUrl, targetVer));
        customUpdateDialog = dialog;
        dialog.show();
    }

    private UpdateInfo fetchLatestReleaseInfo() {
        // 1. Primary: GitHub Releases Latest API
        HttpURLConnection conn = null;
        try {
            URL url = new URL(GITHUB_LATEST_API);
            conn = (HttpURLConnection) url.openConnection();
            conn.setConnectTimeout(7000);
            conn.setReadTimeout(9000);
            conn.setRequestProperty("Accept", "application/vnd.github+json");
            conn.setRequestProperty("User-Agent", "CCTVMonitorAndroid/" + getInstalledVersionName());
            if (conn.getResponseCode() == 200) {
                StringBuilder sb = new StringBuilder();
                try (BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream()))) {
                    String line;
                    while ((line = br.readLine()) != null) sb.append(line);
                }
                JSONObject obj = new JSONObject(sb.toString());
                String tag = obj.optString("tag_name", "").replaceFirst("^[vV]", "").trim();
                String notes = obj.optString("body", "").trim();
                String apkUrl = "";
                JSONArray assets = obj.optJSONArray("assets");
                if (assets != null) {
                    for (int i = 0; i < assets.length(); i++) {
                        JSONObject a = assets.getJSONObject(i);
                        String name = a.optString("name", "");
                        if (name.toLowerCase().endsWith(".apk")) {
                            apkUrl = a.optString("browser_download_url", "");
                            break;
                        }
                    }
                }
                if (apkUrl.isEmpty()) apkUrl = FALLBACK_APK_URL;
                if (!tag.isEmpty()) {
                    return new UpdateInfo(true, tag, apkUrl, "GitHub Releases", notes);
                }
            }
        } catch (Exception ignored) {
        } finally {
            if (conn != null) conn.disconnect();
        }

        // 2. Fallback: Connected Windows/Linux PC Server (/api/health + /download/apk)
        String base = getActiveBaseUrl();
        try {
            URL url = new URL(base + "api/health");
            conn = (HttpURLConnection) url.openConnection();
            conn.setConnectTimeout(3000);
            conn.setReadTimeout(3000);
            if (conn.getResponseCode() == 200) {
                StringBuilder sb = new StringBuilder();
                try (BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream()))) {
                    String line;
                    while ((line = br.readLine()) != null) sb.append(line);
                }
                JSONObject obj = new JSONObject(sb.toString());
                String ver = obj.optString("version", "").replaceFirst("^[vV]", "").trim();
                if (!ver.isEmpty()) {
                    return new UpdateInfo(true, ver, base + "download/apk", "เซิร์ฟเวอร์ในบ้าน", "");
                }
            }
        } catch (Exception ignored) {
        } finally {
            if (conn != null) conn.disconnect();
        }

        return new UpdateInfo(false, "", "", "", "");
    }

    private void checkForAppUpdate(boolean userInitiated) {
        if (updateDownloading) return;
        final String installed = getInstalledVersionName();
        if (userInitiated) {
            btnCheckUpdate.setEnabled(false);
            btnCheckUpdate.setText("กำลังตรวจสอบเวอร์ชันล่าสุด...");
            tvUpdateStatus.setTextColor(Color.parseColor(darkMode ? "#FCD34D" : "#0369A1"));
            tvUpdateStatus.setText("กำลังเช็กเวอร์ชันใหม่จาก GitHub Releases...");
        }

        updatePool.execute(() -> {
            UpdateInfo info = fetchLatestReleaseInfo();
            mainHandler.post(() -> {
                if (isFinishing() || isDestroyed()) return;
                btnCheckUpdate.setEnabled(true);
                if (!info.ok) {
                    if (tvLatestVerBox != null) {
                        tvLatestVerBox.setText("เช็กไม่ได้");
                        tvLatestVerBox.setTextColor(Color.parseColor(darkMode ? "#FCA5A5" : "#DC2626"));
                    }
                    if (userInitiated) {
                        btnCheckUpdate.setText("ตรวจหาและอัปเดตตอนนี้");
                        tvUpdateStatus.setTextColor(Color.parseColor(darkMode ? "#FCA5A5" : "#DC2626"));
                        tvUpdateStatus.setText("ยังตรวจสอบเวอร์ชันล่าสุดไม่ได้ — กรุณาเช็กอินเทอร์เน็ตแล้วลองใหม่");
                    }
                    return;
                }

                latestFoundVersion = info.version;
                latestFoundApkUrl = info.apkUrl;
                latestFoundNotes = info.notes;
                if (tvLatestVerBox != null) {
                    tvLatestVerBox.setText("v" + info.version);
                    tvLatestVerBox.setTextColor(Color.parseColor(darkMode ? "#38BDF8" : "#0284C7"));
                }
                int cmp = compareVersions(info.version, installed);
                if (cmp > 0) {
                    tvUpdateStatus.setTextColor(Color.parseColor(darkMode ? "#7DD3FC" : "#0369A1"));
                    tvUpdateStatus.setText("พบเวอร์ชันใหม่ v" + info.version + " (ปัจจุบัน v" + installed
                            + ") จาก " + info.sourceLabel + " — แตะปุ่มด้านล่างเพื่ออัปเดตทันที");
                    btnCheckUpdate.setText("อัปเดตเป็น v" + info.version + " ทันที");
                    btnForceUpdate.setVisibility(View.GONE);

                    tvBannerUpdate.setText("พบเวอร์ชันใหม่ v" + info.version + " พร้อมอัปเดต");
                    updateBannerVisible = true;
                    if (!isFullscreen) {
                        bannerUpdate.setVisibility(View.VISIBLE);
                    }

                    showCustomUpdateDialog(info.version, info.apkUrl, info.notes, info.sourceLabel);
                    if (autoUpdateEnabled) {
                        startApkDownloadAndInstall(info.apkUrl, info.version);
                    }
                } else {
                    btnCheckUpdate.setText("ตรวจหาและอัปเดตตอนนี้");
                    tvUpdateStatus.setTextColor(Color.parseColor(darkMode ? "#86EFAC" : "#15803D"));
                    tvUpdateStatus.setText("เป็นเวอร์ชันล่าสุดแล้ว (v" + installed + ") • อัปเดตจาก " + info.sourceLabel);
                    if (userInitiated) {
                        btnForceUpdate.setVisibility(View.VISIBLE);
                        Toast.makeText(this, "แอปเป็นเวอร์ชันล่าสุดแล้ว (v" + installed + ")", Toast.LENGTH_SHORT).show();
                    }
                }
            });
        });
    }

    private void startApkDownloadAndInstall(String apkUrl, String targetVersion) {
        if (updateDownloading) return;
        updateDownloading = true;
        btnCheckUpdate.setEnabled(false);
        btnForceUpdate.setEnabled(false);
        btnCheckUpdate.setText("กำลังดาวน์โหลด v" + targetVersion + "...");
        pbUpdate.setVisibility(View.VISIBLE);
        pbUpdate.setIndeterminate(true);
        tvUpdateProgress.setVisibility(View.VISIBLE);
        tvUpdateProgress.setTextColor(Color.parseColor(darkMode ? "#FCD34D" : "#0369A1"));
        tvUpdateProgress.setText("กำลังเชื่อมต่อเพื่อดาวน์โหลดไฟล์ติดตั้ง...");
        if (dlgPbUpdate != null) { dlgPbUpdate.setVisibility(View.VISIBLE); dlgPbUpdate.setIndeterminate(true); }
        if (dlgTvProgress != null) { dlgTvProgress.setVisibility(View.VISIBLE); dlgTvProgress.setText("กำลังดาวน์โหลด v" + targetVersion + "..."); }
        if (dlgBtnNow != null) { dlgBtnNow.setEnabled(false); dlgBtnNow.setText("กำลังดาวน์โหลด..."); }

        updatePool.execute(() -> {
            File outFile = null;
            String errMsg = null;
            try {
                File dir = new File(getCacheDir(), "updates");
                if (!dir.exists()) dir.mkdirs();
                outFile = new File(dir, "CCTV-Monitor-Mobile.apk");

                HttpURLConnection conn = openFollowingRedirects(apkUrl, 6);
                int code = conn.getResponseCode();
                if (code != 200) {
                    throw new Exception("HTTP " + code);
                }
                long total = conn.getContentLengthLong();
                try (InputStream in = conn.getInputStream();
                     FileOutputStream fos = new FileOutputStream(outFile)) {
                    byte[] buf = new byte[16384];
                    long done = 0;
                    int n;
                    long lastUi = 0;
                    while ((n = in.read(buf)) != -1) {
                        fos.write(buf, 0, n);
                        done += n;
                        long now = System.currentTimeMillis();
                        if (now - lastUi >= 150) {
                            lastUi = now;
                            final long dCopy = done;
                            final long tCopy = total;
                            mainHandler.post(() -> {
                                if (isFinishing() || isDestroyed()) return;
                                if (tCopy > 0) {
                                    int pct = (int) Math.min(100, (dCopy * 100L) / tCopy);
                                    String txt = String.format("กำลังดาวน์โหลด %d%% (%.2f / %.2f MB)",
                                            pct, dCopy / 1048576.0, tCopy / 1048576.0);
                                    pbUpdate.setIndeterminate(false);
                                    pbUpdate.setProgress(pct);
                                    tvUpdateProgress.setText(txt);
                                    if (dlgPbUpdate != null) { dlgPbUpdate.setIndeterminate(false); dlgPbUpdate.setProgress(pct); }
                                    if (dlgTvProgress != null) dlgTvProgress.setText(txt);
                                } else {
                                    String txt = String.format("กำลังดาวน์โหลด %.2f MB...", dCopy / 1048576.0);
                                    tvUpdateProgress.setText(txt);
                                    if (dlgTvProgress != null) dlgTvProgress.setText(txt);
                                }
                            });
                        }
                    }
                } finally {
                    conn.disconnect();
                }

                // Verify downloaded file is a real APK (ZIP header 'PK' & >= 500 KB)
                if (outFile.length() < 500_000) {
                    throw new Exception("ไฟล์ดาวน์โหลดไม่สมบูรณ์ (" + outFile.length() + " bytes)");
                }
                byte[] magic = new byte[2];
                try (FileInputStream fis = new FileInputStream(outFile)) {
                    if (fis.read(magic) != 2 || magic[0] != 'P' || magic[1] != 'K') {
                        throw new Exception("รูปแบบไฟล์ APK ไม่ถูกต้อง");
                    }
                }
            } catch (Exception ex) {
                errMsg = ex.getMessage() != null ? ex.getMessage() : "ดาวน์โหลดไม่สำเร็จ";
            }

            final File readyApk = outFile;
            final String finalErr = errMsg;
            mainHandler.post(() -> {
                updateDownloading = false;
                if (isFinishing() || isDestroyed()) return;
                btnCheckUpdate.setEnabled(true);
                btnForceUpdate.setEnabled(true);
                if (finalErr != null || readyApk == null || !readyApk.exists()) {
                    pbUpdate.setVisibility(View.GONE);
                    btnCheckUpdate.setText("ตรวจหาและอัปเดตตอนนี้");
                    tvUpdateProgress.setTextColor(Color.parseColor(darkMode ? "#FCA5A5" : "#DC2626"));
                    tvUpdateProgress.setText("ดาวน์โหลดไม่สำเร็จ: " + (finalErr == null ? "กรุณาลองใหม่" : finalErr));
                    if (dlgPbUpdate != null) dlgPbUpdate.setVisibility(View.GONE);
                    if (dlgTvProgress != null) dlgTvProgress.setText("ดาวน์โหลดไม่สำเร็จ: " + (finalErr == null ? "กรุณาลองใหม่" : finalErr));
                    if (dlgBtnNow != null) { dlgBtnNow.setEnabled(true); dlgBtnNow.setText("ลองใหม่อีกครั้ง"); }
                    return;
                }
                pbUpdate.setIndeterminate(false);
                pbUpdate.setProgress(100);
                tvUpdateProgress.setTextColor(Color.parseColor(darkMode ? "#86EFAC" : "#15803D"));
                tvUpdateProgress.setText("ดาวน์โหลดสำเร็จแล้ว — กำลังเปิดหน้าต่างติดตั้งอัปเดต...");
                btnCheckUpdate.setText("ติดตั้งเวอร์ชัน v" + targetVersion + " เลย");
                if (dlgPbUpdate != null) { dlgPbUpdate.setIndeterminate(false); dlgPbUpdate.setProgress(100); }
                if (dlgTvProgress != null) dlgTvProgress.setText("ดาวน์โหลดเสร็จแล้ว! กำลังเปิดหน้าติดตั้ง...");
                if (dlgBtnNow != null) { dlgBtnNow.setEnabled(true); dlgBtnNow.setText("ติดตั้งเลย"); }
                launchApkInstaller(readyApk);
            });
        });
    }

    private HttpURLConnection openFollowingRedirects(String urlStr, int maxHops) throws Exception {
        String current = urlStr;
        for (int i = 0; i < maxHops; i++) {
            HttpURLConnection c = (HttpURLConnection) new URL(current).openConnection();
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(10000);
            c.setReadTimeout(20000);
            c.setRequestProperty("User-Agent", "CCTVMonitorAndroid/" + getInstalledVersionName());
            int code = c.getResponseCode();
            if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                String loc = c.getHeaderField("Location");
                c.disconnect();
                if (loc == null || loc.isEmpty()) throw new Exception("Redirect ไม่มีปลายทาง");
                current = new URL(new URL(current), loc).toString();
                continue;
            }
            return c;
        }
        throw new Exception("Redirect เกินจำนวนที่กำหนด");
    }

    private void launchApkInstaller(File apkFile) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !getPackageManager().canRequestPackageInstalls()) {
                pendingInstallApk = apkFile;
                Toast.makeText(this, "กรุณาเปิดอนุญาต 'ติดตั้งแอปจากแหล่งนี้' 1 ครั้ง แล้วระบบจะติดตั้งต่อให้อัตโนมัติ", Toast.LENGTH_LONG).show();
                Intent perm = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + getPackageName()));
                startActivity(perm);
                return;
            }
            Uri apkUri = FileProvider.getUriForFile(this, getPackageName() + ".fileprovider", apkFile);
            Intent intent = new Intent(Intent.ACTION_VIEW);
            intent.setDataAndType(apkUri, "application/vnd.android.package-archive");
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(intent);
        } catch (Exception ex) {
            Toast.makeText(this, "เปิดหน้าติดตั้งไม่สำเร็จ: " + ex.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (pendingInstallApk != null && pendingInstallApk.exists()) {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O || getPackageManager().canRequestPackageInstalls()) {
                File f = pendingInstallApk;
                pendingInstallApk = null;
                launchApkInstaller(f);
            }
        }
        if (webView != null) {
            webView.onResume();
            if ("live".equals(currentTab) || "recs".equals(currentTab)) {
                if (serverReachable) {
                    webView.evaluateJavascript("if(typeof loadStatus==='function'){loadStatus(false);}", null);
                } else {
                    connectAndLoad(false);
                }
            }
        }
    }

    @Override
    protected void onDestroy() {
        connectSeq.incrementAndGet();
        ioPool.shutdownNow();
        updatePool.shutdownNow();
        serverProbePool.shutdownNow();
        if (webView != null) {
            webView.loadUrl("about:blank");
            webView.stopLoading();
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }
}
