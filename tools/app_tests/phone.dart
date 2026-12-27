// Copyright (c) 2026 ROKCT INTELLIGENCE (PTY) LTD
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU Affero General Public License as published
// by the Free Software Foundation, version 3.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
// GNU Affero General Public License for more details.
//
// You should have received a copy of the GNU Affero General Public License
// along with this program. If not, see <https://www.gnu.org/licenses/>.

// What an app's own check on the phone works with. The check itself stands
// with the app's code, in its SDK's templates/tour/<app>.<what>.phone.dart:
//
//   Future<void> check(WidgetTester tester, Phone phone) async { ... }
//
// It runs twice: after the walk through the first screens, and once more
// (phone.again) when the app was closed and opened again.

import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

typedef PhoneCheck = Future<void> Function(WidgetTester tester, Phone phone);

class Phone {
  const Phone(this.what, {required this.again, required this.voice, required this.ears});

  /// The check's name, from its file.
  final String what;

  /// The app was closed and opened again.
  final bool again;

  /// Android has a voice (text to speech) and ears (speech to text) for apps
  /// on this phone. A test phone may have neither, which is no fault of an app.
  final bool voice, ears;

  /// Something is wrong. In our own words: this is printed for everybody.
  Future<void> wrong(String why) => say('BAD', what, why);

  /// The page as it is now, for a picture; an empty one counts as wrong.
  Future<void> page(String name) async {
    await say('PAGE', '$what-$name');
    await wait(2500);
  }

  /// A word about how it goes, for whoever reads the answer.
  Future<void> note(String text) => say('NOTE', what, text);

  /// Presses the phone's own buttons: Android's key numbers, 24 is volume up
  /// and 25 is volume down. More than one are held together, for [hold].
  Future<void> press(List<int> keys, {Duration hold = Duration.zero}) async {
    await say('KEY', keys.join('+'), '${hold.inMilliseconds}');
    // open_app.py looks once a second.
    await wait(2500 + hold.inMilliseconds);
  }

  static int _asks = 0;

  /// Says yes to what Android itself asks the person now, such as whether the
  /// app may use the microphone. Gives how often it asked, 0 for not at all.
  Future<int> allow() async {
    final String mine = '${DateTime.now().millisecondsSinceEpoch}-${++_asks}';
    await say('ALLOW', what, mine);
    String answer = '';
    for (int i = 0; i < 60 && !answer.startsWith('$mine:'); i++) {
      await wait(1000);
      answer = await prop('debug.apptest.allowed');
    }
    return int.tryParse(answer.split(':').last) ?? 0;
  }

  /// Waits until [ready], at most [seconds]. False when it never was.
  static Future<bool> until(bool Function() ready, int seconds) async {
    final DateTime end = DateTime.now().add(Duration(seconds: seconds));
    while (DateTime.now().isBefore(end)) {
      try {
        if (ready()) return true;
      } catch (_) {
        // The tree was being rebuilt. Look again.
      }
      await wait(500);
    }
    return false;
  }

  static Future<void> wait(int ms) => Future<void>.delayed(Duration(milliseconds: ms));

  static Future<String> prop(String name) async => (await Process.run('getprop', <String>[name])).stdout.toString().trim();

  static Future<void> say(String kind, String key, [String rest = '']) async {
    try {
      await Process.run('log', <String>['-t', 'APPTEST', '$kind $key $rest']).timeout(const Duration(seconds: 10));
    } catch (_) {
      // open_app.py notices the silence.
    }
  }
}
