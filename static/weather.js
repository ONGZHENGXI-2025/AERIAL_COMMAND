(function() {
    // Elements
    const el = {
        gcsWeatherStatus: document.getElementById('gcsWeatherStatus'),
        gcsTemp: document.getElementById('gcsTemp'),
        gcsWind: document.getElementById('gcsWind'),
        
        uavWeatherStatus: document.getElementById('uavWeatherStatus'),
        uavTemp: document.getElementById('uavTemp'),
        uavWind: document.getElementById('uavWind'),
        uavGusts: document.getElementById('uavGusts')
    };

    if (!el.gcsTemp) return; // Not on the right dashboard

    let baseTemp = 25; // Default fallback
    let baseWind = 3; // Default 3 m/s
    
    // WMO Weather code to text
    function parseWeatherCode(code) {
        if (code === 0) return "Clear sky";
        if (code === 1 || code === 2 || code === 3) return "Partly cloudy";
        if (code === 45 || code === 48) return "Foggy";
        if (code >= 51 && code <= 67) return "Rain/Drizzle";
        if (code >= 71 && code <= 77) return "Snow";
        if (code >= 80 && code <= 82) return "Rain showers";
        if (code >= 95) return "Thunderstorm";
        return "Unknown";
    }

    async function fetchRealWeather(lat, lon) {
        try {
            const res = await fetch(`https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}&current_weather=true&windspeed_unit=ms`);
            const data = await res.json();
            
            if (data && data.current_weather) {
                const cw = data.current_weather;
                baseTemp = cw.temperature;
                baseWind = cw.windspeed;
                
                el.gcsTemp.textContent = `${cw.temperature} °C`;
                el.gcsWind.textContent = `${cw.windspeed} m/s`;
                el.gcsWeatherStatus.textContent = parseWeatherCode(cw.weathercode);
            }
        } catch (e) {
            console.error("Weather fetch failed", e);
            el.gcsWeatherStatus.textContent = "Error";
        }
    }

    function initGroundControlWeather() {
        el.gcsWeatherStatus.textContent = "Locating...";
        if ("geolocation" in navigator) {
            navigator.geolocation.getCurrentPosition((position) => {
                const lat = position.coords.latitude;
                const lon = position.coords.longitude;
                fetchRealWeather(lat, lon);
            }, (error) => {
                // Fallback to Kuala Lumpur if denied
                fetchRealWeather(3.1390, 101.6869);
            });
        } else {
            // Fallback to Kuala Lumpur
            fetchRealWeather(3.1390, 101.6869);
        }
    }

    let emergencyTriggered = false;

    // Mock UAV Environment loop
    function updateMockUAVWeather() {
        // Altitude decreases temperature slightly
        const uavTemp = (baseTemp - 1.2 + (Math.random() * 0.4 - 0.2)).toFixed(1);
        
        // Altitude increases wind, add some gusts
        const uavWind = (baseWind * 1.2 + (Math.random() * 2)).toFixed(1);
        const gusts = (parseFloat(uavWind) + 1 + (Math.random() * 3)).toFixed(1);

        el.uavTemp.textContent = `${uavTemp} °C`;
        el.uavWind.textContent = `${uavWind} m/s`;
        el.uavGusts.textContent = `${gusts} m/s`;
        
        // Emergency logic
        if (parseFloat(gusts) >= 10.0) {
            el.uavWeatherStatus.textContent = "High Turbulence";
            el.uavWeatherStatus.style.color = "#ffc107";
            
            if (!emergencyTriggered) {
                emergencyTriggered = true;
                const emBtn = document.getElementById('modeEmergencyBtn');
                if (emBtn && !emBtn.classList.contains('active')) {
                    emBtn.click();
                    alert("CRITICAL WARNING: Wind speed exceeded 10 m/s! Emergency Stop triggered automatically to prevent drone loss.");
                }
            }
        } else {
            el.uavWeatherStatus.textContent = "Clear / Stable";
            el.uavWeatherStatus.style.color = "#28a745";
            
            // Optionally reset the trigger if wind dies down significantly
            if (parseFloat(gusts) < 7.0) {
                emergencyTriggered = false;
            }
        }
    }

    // Start
    initGroundControlWeather();
    
    // Refresh real weather every 10 mins
    setInterval(initGroundControlWeather, 10 * 60 * 1000);
    
    // Refresh mock Drone weather every 5 minutes (300,000 ms)
    setInterval(updateMockUAVWeather, 5 * 60 * 1000);
    updateMockUAVWeather();

})();
