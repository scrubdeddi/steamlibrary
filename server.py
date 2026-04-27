"""
steamlibrary - Steam Profile Analyzer Backend
Version: library-0.2.2
Flask server with Steam API integration + Steam OpenID Login
"""

from flask import Flask, jsonify, send_from_directory, request, redirect, session, url_for
from flask_cors import CORS
from dotenv import load_dotenv
import requests
import os
import sqlite3
import threading
import time
import re
import urllib.parse

# Load environment variables from .env file
load_dotenv()

app = Flask(__name__, static_folder='.', static_url_path='')
app.secret_key = os.environ.get('SECRET_KEY', 'steamlibrary-secret-change-in-prod-2024')
CORS(app, supports_credentials=True)

# Steam API Key - WIRD AUS .env GELADEN!
STEAM_API_KEY = os.environ.get('STEAM_API_KEY')
if not STEAM_API_KEY:
    print("⚠️ FEHLER: STEAM_API_KEY nicht in .env gefunden!")
    print("Bitte .env Datei erstellen und Steam API Key eintragen!")

DB_PATH = os.path.join(os.path.dirname(__file__), 'leaderboard.db')
db_lock = threading.Lock()

STEAM_OPENID_URL = 'https://steamcommunity.com/openid/login'

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS leaderboard (
            steamid TEXT PRIMARY KEY,
            personaname TEXT,
            avatar TEXT,
            profileurl TEXT,
            library_points INTEGER DEFAULT 0,
            account_value REAL DEFAULT 0,
            steam_level INTEGER DEFAULT 0,
            updated_at INTEGER DEFAULT 0
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS follows (
            follower_steamid TEXT NOT NULL,
            following_steamid TEXT NOT NULL,
            created_at INTEGER DEFAULT 0,
            PRIMARY KEY (follower_steamid, following_steamid)
        )''')
        conn.commit()

init_db()

def upsert_leaderboard(steamid, personaname, avatar, profileurl, steam_level, library_points=None, account_value=None):
    with db_lock:
        with sqlite3.connect(DB_PATH) as conn:
            existing = conn.execute('SELECT library_points, account_value FROM leaderboard WHERE steamid=?', (steamid,)).fetchone()
            lp = library_points if library_points is not None else (existing[0] if existing else 0)
            av = account_value if account_value is not None else (existing[1] if existing else 0)
            # Only update name/avatar/level if provided (non-empty)
            if personaname:
                conn.execute('''INSERT INTO leaderboard (steamid, personaname, avatar, profileurl, steam_level, library_points, account_value, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(steamid) DO UPDATE SET
                        personaname=excluded.personaname, avatar=excluded.avatar,
                        profileurl=excluded.profileurl, steam_level=excluded.steam_level,
                        library_points=excluded.library_points, account_value=excluded.account_value,
                        updated_at=excluded.updated_at
                ''', (steamid, personaname, avatar, profileurl, steam_level, lp, av, int(time.time())))
            else:
                conn.execute('''INSERT INTO leaderboard (steamid, personaname, avatar, profileurl, steam_level, library_points, account_value, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(steamid) DO UPDATE SET
                        library_points=excluded.library_points, account_value=excluded.account_value,
                        updated_at=excluded.updated_at
                ''', (steamid, personaname, avatar, profileurl, steam_level, lp, av, int(time.time())))
            conn.commit()

# ── Steam OpenID ──────────────────────────────────────────────

@app.route('/auth/steam')
def steam_login():
    base_url = request.host_url.rstrip('/')
    params = {
        'openid.ns': 'http://specs.openid.net/auth/2.0',
        'openid.mode': 'checkid_setup',
        'openid.return_to': f'{base_url}/auth/steam/callback',
        'openid.realm': base_url,
        'openid.identity': 'http://specs.openid.net/auth/2.0/identifier_select',
        'openid.claimed_id': 'http://specs.openid.net/auth/2.0/identifier_select',
    }
    return redirect(f"{STEAM_OPENID_URL}?{urllib.parse.urlencode(params)}")

@app.route('/auth/steam/callback')
def steam_callback():
    params = dict(request.args)
    params['openid.mode'] = 'check_authentication'
    verify_resp = requests.post(STEAM_OPENID_URL, data=params, timeout=10)
    if 'is_valid:true' not in verify_resp.text:
        return redirect('/?auth=failed')
    # Extract SteamID from claimed_id
    claimed_id = request.args.get('openid.claimed_id', '')
    match = re.search(r'/openid/id/(\d+)$', claimed_id)
    if not match:
        return redirect('/?auth=failed')
    steamid = match.group(1)
    session['steamid'] = steamid
    session.permanent = True
    return redirect('/?auth=success')

@app.route('/auth/logout')
def logout():
    session.clear()
    return redirect('/')

@app.route('/api/me')
def get_me():
    steamid = session.get('steamid')
    if not steamid:
        return jsonify({'logged_in': False})
    try:
        url = f"https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/?key={STEAM_API_KEY}&steamids={steamid}"
        resp = requests.get(url, timeout=8)
        players = resp.json().get('response', {}).get('players', [])
        if not players:
            return jsonify({'logged_in': False})
        p = players[0]
        return jsonify({
            'logged_in': True,
            'steamid': steamid,
            'personaname': p.get('personaname'),
            'avatar': p.get('avatarfull'),
            'profileurl': p.get('profileurl')
        })
    except Exception:
        return jsonify({'logged_in': True, 'steamid': steamid})

@app.route('/')
def index():
    return send_from_directory('.', 'index.html')

@app.route('/datenschutz.html')
def datenschutz():
    return send_from_directory('.', 'datenschutz.html')

@app.route('/impressum.html')
def impressum():
    return send_from_directory('.', 'impressum.html')

@app.route('/agb.html')
def agb():
    return send_from_directory('.', 'agb.html')

@app.route('/api/follow/<steamid>', methods=['POST'])
def follow_user(steamid):
    me = session.get('steamid')
    if not me:
        return jsonify({'error': 'Not logged in'}), 401
    if me == steamid:
        return jsonify({'error': 'Cannot follow yourself'}), 400
    with db_lock:
        with sqlite3.connect(DB_PATH) as conn:
            try:
                conn.execute('INSERT INTO follows (follower_steamid, following_steamid, created_at) VALUES (?,?,?)',
                             (me, steamid, int(time.time())))
                conn.commit()
                count = conn.execute('SELECT COUNT(*) FROM follows WHERE following_steamid=?', (steamid,)).fetchone()[0]
                return jsonify({'success': True, 'following': True, 'followers': count})
            except sqlite3.IntegrityError:
                return jsonify({'error': 'Already following'}), 409

@app.route('/api/unfollow/<steamid>', methods=['POST'])
def unfollow_user(steamid):
    me = session.get('steamid')
    if not me:
        return jsonify({'error': 'Not logged in'}), 401
    with db_lock:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute('DELETE FROM follows WHERE follower_steamid=? AND following_steamid=?', (me, steamid))
            conn.commit()
            count = conn.execute('SELECT COUNT(*) FROM follows WHERE following_steamid=?', (steamid,)).fetchone()[0]
            return jsonify({'success': True, 'following': False, 'followers': count})

@app.route('/api/follow-status/<steamid>')
def follow_status(steamid):
    me = session.get('steamid')
    with sqlite3.connect(DB_PATH) as conn:
        followers = conn.execute('SELECT COUNT(*) FROM follows WHERE following_steamid=?', (steamid,)).fetchone()[0]
        following_count = conn.execute('SELECT COUNT(*) FROM follows WHERE follower_steamid=?', (steamid,)).fetchone()[0]
        is_following = False
        if me and me != steamid:
            row = conn.execute('SELECT 1 FROM follows WHERE follower_steamid=? AND following_steamid=?', (me, steamid)).fetchone()
            is_following = row is not None
    return jsonify({
        'followers': followers,
        'following_count': following_count,
        'is_following': is_following,
        'is_me': me == steamid
    })

@app.route('/api/followers/<steamid>')
def get_followers(steamid):
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute('''
            SELECT l.steamid, l.personaname, l.avatar, l.profileurl
            FROM follows f JOIN leaderboard l ON f.follower_steamid = l.steamid
            WHERE f.following_steamid=? ORDER BY f.created_at DESC
        ''', (steamid,)).fetchall()
    return jsonify({'followers': [{'steamid': r[0], 'personaname': r[1], 'avatar': r[2], 'profileurl': r[3]} for r in rows]})

@app.route('/api/following/<steamid>')
def get_following(steamid):
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute('''
            SELECT l.steamid, l.personaname, l.avatar, l.profileurl
            FROM follows f JOIN leaderboard l ON f.following_steamid = l.steamid
            WHERE f.follower_steamid=? ORDER BY f.created_at DESC
        ''', (steamid,)).fetchall()
    return jsonify({'following': [{'steamid': r[0], 'personaname': r[1], 'avatar': r[2], 'profileurl': r[3]} for r in rows]})


@app.route('/api/validate/<steamid>')
def validate_steamid(steamid):
    if not steamid.isdigit() or len(steamid) != 17:
        return jsonify({'valid': False, 'error': 'SteamID64 muss 17 Ziffern haben'})
    return jsonify({'valid': True})

@app.route('/api/profile/<steamid>')
def get_profile(steamid):
    try:
        url = f"https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/?key={STEAM_API_KEY}&steamids={steamid}"
        resp = requests.get(url, timeout=10)
        data = resp.json()
        
        if not data.get('response', {}).get('players'):
            return jsonify({'error': 'Profil nicht gefunden oder privat'}), 404
        
        player = data['response']['players'][0]
        
        level_url = f"https://api.steampowered.com/IPlayerService/GetSteamLevel/v1/?key={STEAM_API_KEY}&steamid={steamid}"
        level_resp = requests.get(level_url, timeout=10)
        level_data = level_resp.json()
        steam_level = level_data.get('response', {}).get('player_level', 0)
        
        status_map = {0: 'Offline', 1: 'Online', 2: 'Busy', 3: 'Away', 4: 'Snooze', 5: 'Looking to trade', 6: 'Looking to play'}

        # Save to leaderboard (profile info only, LP/value updated separately)
        try:
            upsert_leaderboard(
                steamid=player.get('steamid'),
                personaname=player.get('personaname'),
                avatar=player.get('avatarfull'),
                profileurl=player.get('profileurl'),
                steam_level=steam_level
            )
        except Exception:
            pass

        return jsonify({
            'steamid': player.get('steamid'),
            'personaname': player.get('personaname'),
            'avatar': player.get('avatarfull'),
            'profileurl': player.get('profileurl'),
            'personastate': player.get('personastate', 0),
            'status': status_map.get(player.get('personastate', 0), 'Unknown'),
            'gameextrainfo': player.get('gameextrainfo'),
            'gameid': player.get('gameid'),
            'timecreated': player.get('timecreated'),
            'steam_level': steam_level
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/games/<steamid>')
def get_games(steamid):
    try:
        url = f"https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/?key={STEAM_API_KEY}&steamid={steamid}&include_appinfo=1&include_played_free_games=1"
        resp = requests.get(url, timeout=15)
        data = resp.json()
        
        games = data.get('response', {}).get('games', [])
        game_count = data.get('response', {}).get('game_count', 0)
        games.sort(key=lambda x: x.get('playtime_forever', 0), reverse=True)
        total_playtime = sum(g.get('playtime_forever', 0) for g in games)
        
        return jsonify({
            'game_count': game_count,
            'total_playtime_minutes': total_playtime,
            'total_playtime_hours': round(total_playtime / 60, 1),
            'games': [{
                'appid': g.get('appid'),
                'name': g.get('name'),
                'playtime_forever': g.get('playtime_forever', 0),
                'playtime_hours': round(g.get('playtime_forever', 0) / 60, 1),
                'img_icon_url': f"https://media.steampowered.com/steamcommunity/public/images/apps/{g.get('appid')}/{g.get('img_icon_url')}.jpg" if g.get('img_icon_url') else None,
                'header_image': f"https://cdn.cloudflare.steamstatic.com/steam/apps/{g.get('appid')}/header.jpg"
            } for g in games]
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/achievements_summary/<steamid>')
def get_achievements_summary(steamid):
    """Fast: get per-game achievement counts — same data as Steam achievements page."""
    try:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        games_url = f"https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/?key={STEAM_API_KEY}&steamid={steamid}&include_appinfo=1&include_played_free_games=1"
        games_resp = requests.get(games_url, timeout=15)
        games_data = games_resp.json()
        games = games_data.get('response', {}).get('games', [])

        if not games:
            return jsonify({'error': 'No games found or profile is private', 'games': [], 'total_unlocked': 0, 'total_achievements': 0, 'perfect_games': 0, 'completion_percentage': 0})

        # Check all games, sorted by playtime (most played first = most relevant)
        games.sort(key=lambda x: x.get('playtime_forever', 0), reverse=True)
        games_to_check = games[:150]  # check up to 150 games

        game_results = []
        total_unlocked = 0
        total_achievements = 0
        perfect_games = 0

        def check_game(game):
            appid = game.get('appid')
            try:
                url = f"https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/?key={STEAM_API_KEY}&steamid={steamid}&appid={appid}"
                r = requests.get(url, timeout=12)
                if r.status_code != 200:
                    return None
                data = r.json()
                if not data.get('playerstats', {}).get('success'):
                    return None
                achs = data.get('playerstats', {}).get('achievements', [])
                if not achs:
                    return None  # game has no achievements
                completed = sum(1 for a in achs if a.get('achieved'))
                if completed == 0:
                    return None  # skip games with 0 unlocked
                return {
                    'appid': appid,
                    'name': game.get('name', 'Unknown'),
                    'completed': completed,
                    'total': len(achs)
                }
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=20) as executor:
            futures = [executor.submit(check_game, g) for g in games_to_check]
            for future in as_completed(futures):
                res = future.result()
                if res:
                    game_results.append(res)
                    total_unlocked += res['completed']
                    total_achievements += res['total']
                    if res['completed'] == res['total']:
                        perfect_games += 1

        # Sort: perfect games first, then by completion %, then by count
        game_results.sort(key=lambda x: (
            -(1 if x['completed'] == x['total'] else 0),
            -(x['completed'] / x['total']) if x['total'] > 0 else 0,
            -x['completed']
        ))

        return jsonify({
            'games': game_results,
            'total_unlocked': total_unlocked,
            'total_achievements': total_achievements,
            'perfect_games': perfect_games,
            'completion_percentage': round((total_unlocked / total_achievements) * 100, 1) if total_achievements > 0 else 0
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/achievements/<steamid>')
def get_achievements(steamid):
    try:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        games_url = f"https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/?key={STEAM_API_KEY}&steamid={steamid}&include_appinfo=1"
        games_resp = requests.get(games_url, timeout=15)
        games_data = games_resp.json()
        games = games_data.get('response', {}).get('games', [])

        if not games:
            return jsonify({'total_achievements': 0, 'total_unlocked': 0, 'perfect_games': 0, 'completion_percentage': 0, 'achievements': []})

        all_achievements = []
        total_achievements = 0
        total_unlocked = 0
        perfect_games = 0

        games.sort(key=lambda x: x.get('playtime_forever', 0), reverse=True)
        games_to_check = games[:50]

        def fetch_game_achievements(game):
            appid = game.get('appid')
            game_name = game.get('name', 'Unknown')
            result = {'achievements': [], 'total': 0, 'unlocked': 0, 'perfect': False}
            try:
                ach_url = f"https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/?key={STEAM_API_KEY}&steamid={steamid}&appid={appid}&l=english"
                ach_resp = requests.get(ach_url, timeout=12)
                if ach_resp.status_code != 200:
                    return result
                ach_data = ach_resp.json()
                if not ach_data.get('playerstats', {}).get('success'):
                    return result
                player_achievements = ach_data.get('playerstats', {}).get('achievements', [])
                if not player_achievements:
                    return result

                # Fetch schema for display names/icons (global stats optional)
                schema_map = {}
                try:
                    schema_r = requests.get(f"https://api.steampowered.com/ISteamUserStats/GetSchemaForGame/v2/?key={STEAM_API_KEY}&appid={appid}&l=english", timeout=12)
                    for a in schema_r.json().get('game', {}).get('availableGameStats', {}).get('achievements', []):
                        schema_map[a.get('name')] = {
                            'displayName': a.get('displayName', a.get('name')),
                            'description': a.get('description', ''),
                            'icon': a.get('icon', ''),
                        }
                except Exception:
                    pass

                # Global rarity (best effort, don't fail without it)
                global_stats = {}
                try:
                    gr = requests.get(f"https://api.steampowered.com/ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2/?gameid={appid}", timeout=10)
                    for a in gr.json().get('achievementpercentages', {}).get('achievements', []):
                        global_stats[a.get('name')] = a.get('percent', 50)
                except Exception:
                    pass

                game_unlocked = 0
                for ach in player_achievements:
                    api_name = ach.get('apiname')
                    achieved = ach.get('achieved', 0)
                    unlock_time = ach.get('unlocktime', 0)
                    rarity = global_stats.get(api_name, 50)
                    schema = schema_map.get(api_name, {})
                    if achieved:
                        game_unlocked += 1
                        result['achievements'].append({
                            'apiname': api_name,
                            'name': schema.get('displayName', api_name),
                            'description': schema.get('description', ''),
                            'achieved': achieved,
                            'unlocktime': unlock_time,
                            'rarity': round(rarity, 2),
                            'icon': schema.get('icon', ''),
                            'game_name': game_name,
                            'appid': appid
                        })

                result['total'] = len(player_achievements)
                result['unlocked'] = game_unlocked
                result['perfect'] = (game_unlocked == len(player_achievements) and len(player_achievements) > 0)
            except Exception:
                pass
            return result

        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = {executor.submit(fetch_game_achievements, game): game for game in games_to_check}
            for future in as_completed(futures):
                try:
                    res = future.result()   # no timeout — let each thread finish naturally
                    all_achievements.extend(res['achievements'])
                    total_achievements += res['total']
                    total_unlocked += res['unlocked']
                    if res['perfect']:
                        perfect_games += 1
                except Exception:
                    continue

        all_achievements.sort(key=lambda x: -x.get('unlocktime', 0))

        return jsonify({
            'total_achievements': total_achievements,
            'total_unlocked': total_unlocked,
            'perfect_games': perfect_games,
            'completion_percentage': round((total_unlocked / total_achievements) * 100, 1) if total_achievements > 0 else 0,
            'achievements': all_achievements
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/friends/<steamid>')
def get_friends(steamid):
    try:
        url = f"https://api.steampowered.com/ISteamUser/GetFriendList/v1/?key={STEAM_API_KEY}&steamid={steamid}"
        resp = requests.get(url, timeout=10)
        data = resp.json()
        
        friends = data.get('friendslist', {}).get('friends', [])
        if not friends:
            return jsonify({'friends': [], 'total': 0, 'online': 0})
        
        friend_ids = [f.get('steamid') for f in friends]
        all_friend_data = []
        
        for i in range(0, len(friend_ids), 100):
            batch = friend_ids[i:i+100]
            ids_str = ','.join(batch)
            summary_url = f"https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/?key={STEAM_API_KEY}&steamids={ids_str}"
            summary_resp = requests.get(summary_url, timeout=10)
            summary_data = summary_resp.json()
            all_friend_data.extend(summary_data.get('response', {}).get('players', []))
        
        status_map = {0: 'Offline', 1: 'Online', 2: 'Busy', 3: 'Away', 4: 'Snooze', 5: 'Looking to trade', 6: 'Looking to play'}
        
        friend_list = []
        online_count = 0
        
        for f in all_friend_data:
            state = f.get('personastate', 0)
            if state > 0:
                online_count += 1
            
            friend_list.append({
                'steamid': f.get('steamid'),
                'personaname': f.get('personaname'),
                'avatar': f.get('avatarfull'),
                'personastate': state,
                'status': status_map.get(state, 'Unknown'),
                'gameextrainfo': f.get('gameextrainfo'),
                'gameid': f.get('gameid'),
                'profileurl': f.get('profileurl')
            })
        
        friend_list.sort(key=lambda x: (-x['personastate'], x['personaname'].lower()))
        
        return jsonify({
            'friends': friend_list,
            'total': len(friend_list),
            'online': online_count
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/recent/<steamid>')
def get_recent(steamid):
    try:
        url = f"https://api.steampowered.com/IPlayerService/GetRecentlyPlayedGames/v1/?key={STEAM_API_KEY}&steamid={steamid}"
        resp = requests.get(url, timeout=10)
        data = resp.json()
        
        games = data.get('response', {}).get('games', [])
        total_count = data.get('response', {}).get('total_count', 0)
        
        return jsonify({
            'total_count': total_count,
            'games': [{
                'appid': g.get('appid'),
                'name': g.get('name'),
                'playtime_2weeks': g.get('playtime_2weeks', 0),
                'playtime_2weeks_hours': round(g.get('playtime_2weeks', 0) / 60, 1),
                'playtime_forever': g.get('playtime_forever', 0),
                'header_image': f"https://cdn.cloudflare.steamstatic.com/steam/apps/{g.get('appid')}/header.jpg"
            } for g in games]
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/value/<steamid>')
def get_account_value(steamid):
    """Calculate account value based on current store prices (initial price)"""
    try:
        # Get owned games
        games_url = f"https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/?key={STEAM_API_KEY}&steamid={steamid}&include_appinfo=1"
        games_resp = requests.get(games_url, timeout=15)
        games_data = games_resp.json()
        games = games_data.get('response', {}).get('games', [])
        
        total_value = 0
        free_games = 0
        priced_games = []
        
        # Get prices for games (batch requests)
        appids = [str(g['appid']) for g in games]
        
        # Process in batches of 50
        for i in range(0, len(appids), 50):
            batch = appids[i:i+50]
            try:
                price_url = "https://store.steampowered.com/api/appdetails"
                params = {'appids': ','.join(batch), 'cc': 'de', 'filters': 'price_overview'}
                price_resp = requests.get(price_url, params=params, timeout=10)
                
                if price_resp.status_code == 200:
                    price_data = price_resp.json()
                    
                    for appid in batch:
                        app_data = price_data.get(appid, {})
                        if app_data.get('success') and app_data.get('data'):
                            price_info = app_data['data'].get('price_overview', {})
                            if price_info:
                                # Price is in cents - use initial (full) price
                                price = price_info.get('initial', 0) / 100
                                total_value += price
                                game = next((g for g in games if str(g.get('appid')) == appid), None)
                                priced_games.append({
                                    'appid': int(appid),
                                    'name': game.get('name') if game else 'Unknown',
                                    'price': price
                                })
                            else:
                                free_games += 1
            except Exception:
                continue
        
        priced_games.sort(key=lambda x: -x['price'])

        # Update leaderboard
        try:
            upsert_leaderboard(steamid=steamid, personaname='', avatar='', profileurl='', steam_level=0, account_value=round(total_value, 2))
        except Exception:
            pass

        return jsonify({
            'total_value': round(total_value, 2),
            'currency': 'EUR',
            'games_with_price': len(priced_games),
            'free_games': free_games,
            'total_games': len(games),
            'top_games': priced_games[:20]
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/librarypoints/<steamid>')
def get_library_points(steamid):
    """Count perfect games (100% achievements) = Library Points"""
    try:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        games_url = f"https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/?key={STEAM_API_KEY}&steamid={steamid}&include_appinfo=1"
        games_resp = requests.get(games_url, timeout=15)
        games_data = games_resp.json()
        games = games_data.get('response', {}).get('games', [])

        if not games:
            return jsonify({'library_points': 0, 'perfect_games': []})

        games.sort(key=lambda x: x.get('playtime_forever', 0), reverse=True)
        games_to_check = [g for g in games if g.get('playtime_forever', 0) > 0][:80]

        perfect_games = []

        def check_perfect(game):
            appid = game.get('appid')
            try:
                url = f"https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/?key={STEAM_API_KEY}&steamid={steamid}&appid={appid}"
                r = requests.get(url, timeout=6)
                data = r.json()
                if not data.get('playerstats', {}).get('success'):
                    return None
                achievements = data.get('playerstats', {}).get('achievements', [])
                if not achievements:
                    return None
                if all(a.get('achieved', 0) for a in achievements):
                    return {
                        'appid': appid,
                        'name': game.get('name', 'Unknown'),
                        'achievement_count': len(achievements),
                        'header_image': f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg"
                    }
            except Exception:
                pass
            return None

        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(check_perfect, g) for g in games_to_check]
            for f in as_completed(futures):
                result = f.result()
                if result:
                    perfect_games.append(result)

        # Update leaderboard
        try:
            upsert_leaderboard(steamid=steamid, personaname='', avatar='', profileurl='', steam_level=0, library_points=len(perfect_games))
        except Exception:
            pass

        return jsonify({
            'library_points': len(perfect_games),
            'perfect_games': perfect_games
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# Genre keyword mapping for vibe checker
GENRE_KEYWORDS = {
    'soulslike': ['souls', 'elden', 'dark souls', 'sekiro', 'bloodborne', 'nioh', 'lies of p', 'remnant', 'mortal shell', 'hellpoint', 'lords of the fallen', 'thymesia', 'star wars jedi', 'blasphemous', 'hollow knight', 'salt and sacrifice'],
    'fps': ['counter-strike', 'cs2', 'valorant', 'call of duty', 'battlefield', 'overwatch', 'apex', 'titanfall', 'quake', 'doom', 'halo', 'rainbow six', 'hunt: showdown', 'escape from tarkov', 'insurgency', 'ready or not', 'payday', 'left 4 dead', 'team fortress', 'half-life', 'bioshock', 'metro', 'far cry', 'crysis', 'borderlands', 'wolfenstein'],
    'horror': ['resident evil', 'silent hill', 'dead space', 'amnesia', 'outlast', 'alien isolation', 'the forest', 'subnautica', 'visage', 'phasmophobia', 'little nightmares', 'soma', 'layers of fear', 'evil within', 'until dawn', 'the quarry', 'dread templar', 'fear', 'condemned', 'penumbra', 'fnaf', 'five nights'],
    'rpg': ['witcher', 'skyrim', 'fallout', 'dragon age', 'mass effect', 'cyberpunk', 'baldur', 'divinity', 'pathfinder', 'pillars of eternity', 'tyranny', 'torment', 'wasteland', 'disco elysium', 'tales of', 'persona', 'final fantasy', 'dragon quest', 'monster hunter', 'nier', 'kingdom come', 'gothic', 'risen', 'elex', 'greedfall'],
    'strategy': ['civilization', 'total war', 'age of empires', 'starcraft', 'command & conquer', 'xcom', 'crusader kings', 'europa universalis', 'hearts of iron', 'victoria', 'stellaris', 'anno', 'tropico', 'cities: skylines', 'rimworld', 'dwarf fortress', 'factorio', 'satisfactory', 'oxygen not included', 'frostpunk', 'they are billions', 'company of heroes'],
    'survival': ['rust', 'ark', 'the forest', 'green hell', 'subnautica', 'valheim', 'minecraft', 'terraria', 'dont starve', "don't starve", 'stranded deep', 'raft', 'the long dark', 'project zomboid', 'dayz', 'unturned', 'no mans sky', 'astroneer', 'hardspace', '7 days to die'],
    'racing': ['forza', 'gran turismo', 'need for speed', 'dirt', 'f1', 'assetto corsa', 'iracing', 'project cars', 'beam.ng', 'beamng', 'wreckfest', 'rocket league', 'mario kart', 'trackmania', 'the crew', 'burnout'],
    'sports': ['fifa', 'pes', 'nba', 'nhl', 'madden', 'mlb', 'tennis', 'golf', 'football manager', 'wrestling', 'ufc'],
    'indie': ['stardew', 'hollow knight', 'celeste', 'hades', 'dead cells', 'enter the gungeon', 'binding of isaac', 'cuphead', 'ori and', 'undertale', 'deltarune', 'shovel knight', 'rogue legacy', 'returnal', 'slay the spire', 'inscryption', 'vampire survivors']
}

@app.route('/api/buried/<steamid>')
def get_buried_games(steamid):
    """Returns the most neglected / buried games in the library"""
    try:
        games_url = f"https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/?key={STEAM_API_KEY}&steamid={steamid}&include_appinfo=1&include_played_free_games=1"
        resp = requests.get(games_url, timeout=15)
        data = resp.json()
        games = data.get('response', {}).get('games', [])

        if not games:
            return jsonify({'buried': [], 'total_owned': 0, 'total_unplayed': 0, 'shame_score': 0})

        now = int(time.time())
        buried = []

        for g in games:
            playtime = g.get('playtime_forever', 0)
            last_played = g.get('rtime_last_played', 0)
            name = g.get('name', 'Unknown')
            appid = g.get('appid')

            # Criteria for "buried":
            # 1. Never played (0 minutes)
            # 2. Played under 30 minutes and haven't touched in >1 year (or never)
            # 3. Played under 60 minutes and last played >2 years ago

            years_since = (now - last_played) / (365.25 * 24 * 3600) if last_played > 0 else 99

            if playtime == 0:
                shame = 100
                reason = "Never launched"
                category = "unplayed"
            elif playtime < 30 and (last_played == 0 or years_since > 1):
                shame = 85 - int(playtime)
                reason = f"Played {round(playtime/60,1)}h — then abandoned"
                category = "abandoned_early"
            elif playtime < 60 and years_since > 2:
                shame = 60 - int(playtime / 2)
                reason = f"Played {round(playtime/60,1)}h — {int(years_since)}+ years ago"
                category = "forgotten"
            elif playtime > 0 and years_since > 5:
                shame = max(10, 50 - int(playtime / 60))
                reason = f"{round(playtime/60,1)}h — last played {int(years_since)} years ago"
                category = "ancient"
            else:
                continue

            buried.append({
                'appid': appid,
                'name': name,
                'playtime_minutes': playtime,
                'playtime_hours': round(playtime / 60, 1),
                'last_played': last_played,
                'years_since': round(years_since, 1) if last_played > 0 else None,
                'shame_score': max(0, min(100, shame)),
                'reason': reason,
                'category': category,
                'header_image': f"https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/header.jpg"
            })

        # Sort by shame score desc
        buried.sort(key=lambda x: -x['shame_score'])

        total_unplayed = sum(1 for g in games if g.get('playtime_forever', 0) == 0)
        overall_shame = round((total_unplayed / len(games)) * 100) if games else 0

        return jsonify({
            'buried': buried[:50],
            'total_owned': len(games),
            'total_unplayed': total_unplayed,
            'shame_score': overall_shame
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/vibe/<steamid>')
def get_vibe(steamid):
    """Analyze gaming vibe based on recently played games"""
    try:
        recent_url = f"https://api.steampowered.com/IPlayerService/GetRecentlyPlayedGames/v1/?key={STEAM_API_KEY}&steamid={steamid}&count=20"
        recent_resp = requests.get(recent_url, timeout=10)
        recent_data = recent_resp.json()
        recent_games = recent_data.get('response', {}).get('games', [])

        profile_url = f"https://api.steampowered.com/ISteamUser/GetPlayerSummaries/v2/?key={STEAM_API_KEY}&steamids={steamid}"
        profile_resp = requests.get(profile_url, timeout=8)
        profile_data = profile_resp.json()
        player = profile_data.get('response', {}).get('players', [{}])[0]
        currently_playing = player.get('gameextrainfo')
        current_gameid = player.get('gameid')

        def detect_genres(name):
            name_lower = name.lower()
            matched = []
            for genre, keywords in GENRE_KEYWORDS.items():
                if any(kw in name_lower for kw in keywords):
                    matched.append(genre)
            return matched if matched else ['indie']

        vibe_games = []
        genre_counts = {}

        for g in recent_games:
            name = g.get('name', '')
            genres = detect_genres(name)
            for genre in genres:
                genre_counts[genre] = genre_counts.get(genre, 0) + g.get('playtime_2weeks', 0)
            vibe_games.append({
                'appid': g.get('appid'),
                'name': name,
                'playtime_2weeks': g.get('playtime_2weeks', 0),
                'playtime_2weeks_hours': round(g.get('playtime_2weeks', 0) / 60, 1),
                'playtime_forever_hours': round(g.get('playtime_forever', 0) / 60, 1),
                'header_image': f"https://cdn.cloudflare.steamstatic.com/steam/apps/{g.get('appid')}/header.jpg",
                'genres': genres
            })

        top_genre = max(genre_counts, key=genre_counts.get) if genre_counts else None

        current_game_info = None
        if currently_playing and current_gameid:
            current_game_info = {
                'name': currently_playing,
                'appid': current_gameid,
                'header_image': f"https://cdn.cloudflare.steamstatic.com/steam/apps/{current_gameid}/header.jpg",
                'genres': detect_genres(currently_playing)
            }

        return jsonify({
            'currently_playing': current_game_info,
            'top_genre': top_genre,
            'genre_counts': genre_counts,
            'games': vibe_games
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/leaderboard')
def get_leaderboard():
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            top_lp = conn.execute(
                'SELECT * FROM leaderboard WHERE library_points > 0 AND personaname != "" ORDER BY library_points DESC LIMIT 50'
            ).fetchall()
            top_value = conn.execute(
                'SELECT * FROM leaderboard WHERE account_value > 0 AND personaname != "" ORDER BY account_value DESC LIMIT 50'
            ).fetchall()
        return jsonify({
            'top_lp': [dict(r) for r in top_lp],
            'top_value': [dict(r) for r in top_value]
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/online-players')
def get_online_players():
    try:
        # Get the actual Steam online player count from the Steam stat API
        url = "https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/?appid=0"
        resp = requests.get(url, timeout=10)
        data = resp.json()
        player_count = data.get('response', {}).get('player_count', 0)
        if player_count and player_count > 1000000:
            return jsonify({'online_players': player_count, 'source': 'api'})
        # Fallback: try the Steam store page stat
        try:
            store_url = "https://store.steampowered.com/stats/Steam-Game-and-Player-Statistics"
            store_resp = requests.get(store_url, timeout=8, headers={'User-Agent': 'Mozilla/5.0'})
            import re
            match = re.search(r'"current_users"\s*:\s*(\d+)', store_resp.text)
            if match:
                return jsonify({'online_players': int(match.group(1)), 'source': 'store'})
        except Exception:
            pass
        return jsonify({'online_players': player_count if player_count > 0 else 30000000, 'source': 'api'})
    except Exception as e:
        return jsonify({'online_players': 30000000, 'source': 'fallback', 'error': str(e)})

if __name__ == '__main__':
    if not STEAM_API_KEY:
        print("⚠️  WARNING: STEAM_API_KEY not set!")
        print("   Set it with: export STEAM_API_KEY='your_key_here'")
        print("   Get your key at: https://steamcommunity.com/dev/apikey")
    else:
        print("✓ Steam API Key loaded")
    
    print("\n🎮 Starting steamlibrary server...")
    print("   Open http://localhost:5000 in your browser\n")
    app.run(debug=True, port=5000, host='0.0.0.0')