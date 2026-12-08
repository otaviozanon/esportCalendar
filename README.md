<div align="center">

# 📅 EsportCalendar

Automatic esports calendar generator in iCalendar format (.ics). Tracks matches from CS2, Valorant, League of Legends, and Rocket League from Brazilian teams.
</div> 

## 🌐 Live Website

**🔗 Frontend :** [https://otaviozanon.github.io/esportCalendar/](https://otaviozanon.github.io/esportCalendar/)

**📅 Calendar (.ics):** [https://is.gd/EsportCalendar](https://is.gd/EsportCalendar)

## 📖 About

`esportCalendar` is a Python script that automates the creation of iCalendar (.ics) files for esports events. It solves the challenge of manually tracking tournaments and esports matches across different platforms, simplifying the process by scraping data from the [Liquipedia](https://liquipedia.net) API (CS2) and [egamersworld](https://egamersworld.com) (primary, other games) with [tips.gg](https://tips.gg) as fallback, and generating a calendar file compatible with Google Calendar, Outlook, and Apple Calendar.

**Target audience:** Esports enthusiasts, professional players, teams, and organizations who want to track events without manual entry.

## ✨ Features

- 🎯 **Automatic Generation**: Creates iCalendar (.ics) files from esports event data
- 🌐 **Web Scraping**: CS2 via [Liquipedia](https://liquipedia.net) API (free, no proxy); other games from [egamersworld](https://egamersworld.com) (primary) with automatic fallback to [tips.gg](https://tips.gg), using Scrape.do or Bright Data
- 📅 **iCalendar Format**: Generates calendars in standard format, compatible with any calendar application
- 🎮 **Multiple Esports**: Supports CS2, Valorant, League of Legends, and Rocket League
- 🇧🇷 **Brazilian Teams**: Tracks specific Brazilian teams in each game
- ⚡ **Source Fallback**: CS2: Liquipedia → egamersworld → tips.gg. Other games: egamersworld → tips.gg (auto-switches on scrape failure)
- 🔄 **Dual-API**: egamersworld via Scrape.do; tips.gg via Bright Data (with Scrape.do fallback). CS2 uses no paid quota
- 🔄 **Smart Scheduling**: CS2 every 60min, others 2x/day (auto-adjusts on API fallback)
- 🪶 **Lightweight**: No heavy dependencies (no Selenium/ChromeDriver)
- 🔔 **Reminders**: Adds alerts 15 minutes before each event

## 🌐 Frontend

The dashboard is built with a modular architecture:

- **GSAP**: High-performance animations
- **Lucide**: Modern icon set
- **Tailwind CSS**: Utility-first styling
- **ical.js**: Live calendar parsing
- **ES6 Modules**: Clean, component-based logic

### Live Calendar

Real-time upcoming matches display:

- Auto-refresh every 5 minutes
- Filter by game (CS2, VAL, LOL, RL)
- Responsive card-based layout
- Grouped by esport with event counts

## ❓ FAQ

**Q: What timezone is used?**
A: America/Sao_Paulo (BRT)

**Q: How do I import the calendar?**
A: Open the `calendar.ics` file and import it into your calendar (Google Calendar, Outlook, Apple Calendar, etc) || Or if wanna use this calendar, use subscribe calendar: `https://is.gd/EsportCalendar`

## 📝 License

This project is under the GPL-3.0 License. See the LICENSE file for details.

## 🙏 Acknowledgments

- [Liquipedia](https://liquipedia.net) - CS2 match data source (free API)
- [egamersworld](https://egamersworld.com) - Esports data source (primary, other games)
- [tips.gg](https://tips.gg) - Esports data source (fallback)
- [Bright Data](https://brightdata.com) - Primary web scraping API (5k free/month)
- [Scrape.do](https://scrape.do) - Fallback web scraping API (1k free/month)
- [icalendar](https://github.com/icalendar/icalendar) - .ics file generation
- [requests](https://github.com/psf/requests) - HTTP requests
- [beautifulsoup4](https://www.crummy.com/software/BeautifulSoup/) - HTML parsing
- [pytz](https://pypi.org/project/pytz/) - Timezone management
