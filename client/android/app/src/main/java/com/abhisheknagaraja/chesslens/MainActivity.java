package com.abhisheknagaraja.chesslens;

import android.os.Bundle;
import android.webkit.WebView;
import androidx.activity.OnBackPressedCallback;
import androidx.appcompat.app.AppCompatDelegate;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {

    static {
        // ChessNow is always dark: light status bar icons, dark system dialogs
        AppCompatDelegate.setDefaultNightMode(AppCompatDelegate.MODE_NIGHT_YES);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        // Back button and gesture: static/js/android-back.js answers true when it
        // closed a sheet or changed screen. Pages without that script (such as Compare) go
        // back in the web view. Otherwise leave the app, still running.
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                WebView page = getBridge().getWebView();
                page.evaluateJavascript(
                    "window.handleAndroidBack ? !!window.handleAndroidBack() : null",
                    handled -> {
                        if ("true".equals(handled)) return;
                        if ("null".equals(handled) && page.canGoBack()) page.goBack();
                        else moveTaskToBack(true);
                    }
                );
            }
        });
    }
}
