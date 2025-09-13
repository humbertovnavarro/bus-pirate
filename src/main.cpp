#include <WiFi.h>
#include <ESPAsyncWebServer.h>
#include "secrets.h"
#include "frontend.h"

AsyncWebServer server(80);
AsyncWebSocket ws("/ws");

void setupWiFi() {
    WiFi.begin(SSID, PASSWORD);
    Serial.print("Connecting to WiFi");
    while (WiFi.status() != WL_CONNECTED) {
        delay(500);
        Serial.print(".");
    }
    Serial.println("\nWiFi connected: " + WiFi.localIP().toString());
}

void onWsEvent(AsyncWebSocket *server, AsyncWebSocketClient *client, AwsEventType type,
               void *arg, uint8_t *data, size_t len) {

    if(type == WS_EVT_CONNECT) {
        client->text("{\"status\":\"connected\"}");
        Serial.printf("Client connected: %u\n", client->id());
        return;
    } 
    else if(type == WS_EVT_DISCONNECT) {
        Serial.printf("Client disconnected: %u\n", client->id());
        return;
    }
    else if(type == WS_EVT_DATA) {
        client->text("hello");
    }
}

void setupWebSocket() {
    ws.onEvent(onWsEvent);
    server.addHandler(&ws);
}

void setupServer() {
    server.onNotFound(serveStatic);
    server.begin();
}

void setup() {
    Serial.begin(115200);
    frontendInit();
    setupWiFi();
}

void loop() {
    ws.cleanupClients();
    vTaskDelay(pdMS_TO_TICKS(100));
}
