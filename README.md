# schedule-autodraft

日程調整のメールが届いたら、Google カレンダーの空きから候補日時を選び、返信の下書きを Gmail に入れ、候補の時間帯をカレンダーに仮押さえしておく Claude Code の skill です。

あなたがやるのは、下書きを読んで送ることと、相手が選んだ日を確定することだけです。メールを勝手に送ることはありません。

Gmail とカレンダーの操作には、Google 公式の Workspace CLI（gwscli）を使います。

## できること

1. 受信箱から、日程調整を求めていそうなメールを見つけます（「ご都合のよい日時」「候補日」「お打ち合わせ」「availability」「schedule a call」など）。
2. 本文を読み、どの型の依頼かを決めます。

   | 型 | 例 | すること |
   |---|---|---|
   | 候補を求める | 「ご都合のよい日時を 3 つほどお知らせください」 | 候補を 3 つ出す |
   | 範囲を提示 | 「12/8〜10 の 13〜17 時でいかがでしょうか」 | 範囲の中の空きから 1〜2 枠を返す |
   | 予約リンク | 予約ページの URL が届いた | 何も作らず、知らせるだけ |
   | 確定済み・対象外 | 会議 URL の案内、営業の一斉配信 | 何もしない |

3. カレンダーの空きを読み、土日・祝日・昼休みを避けて、別々の日に午前と午後が交互になるよう候補を選びます。
4. 候補の時間帯をカレンダーに「仮押さえ｜相手｜件名」として入れます。参加者は入れず、通知も出しません。
5. 候補日時を書いた返信を、元のスレッドへの返信の下書きとして Gmail に入れます。署名は Gmail に登録したものが付きます。
6. 相手が日を選んだら、1 つのコマンドで選ばれた枠を確定し、残りの仮押さえを消します。

Mac の launchd に登録すると、15 分ごとに受信箱を見て、ここまでを自動で行います。

## 必要なもの

- macOS（自動で動かす場合。手で使うだけなら Linux でも動きます）
- [Claude Code](https://docs.claude.com/en/docs/claude-code)
- Python 3（標準ライブラリだけを使います）
- gwscli にログイン済みであること。使う権限は次の 4 つです。
  - Gmail の読み取り（`gmail search_threads`・`get_thread`・`list_drafts`）
  - Gmail の下書き作成（`gmail create_draft`）
  - カレンダーの読み書き（`calendar list_calendars`・`list_events`・`suggest_time`・`create_event`・`update_event`・`delete_event`）
  - Google Cloud のプロジェクトで、Gmail とカレンダーの MCP API を有効にすること

gwscli は Developer Preview の CLI です。使うには [Google Workspace Developer Preview Program](https://developers.google.com/workspace/preview) への登録と、Google Cloud のプロジェクトで作った OAuth クライアントが要ります。導入は次のコマンドです。

```bash
curl -fsSL https://dl.google.com/workspace-cli/install.sh | bash
gwscli auth setup --oauth_client_file=/path/to/client_secret.json
gwscli auth login "gmail search_threads" "gmail get_thread" "gmail list_drafts" "gmail create_draft" \
  "calendar list_calendars" "calendar list_events" "calendar suggest_time" \
  "calendar create_event" "calendar update_event" "calendar delete_event"
```

コマンドを並べてログインすると、この skill に要る権限だけが付きます。

## 入れ方

```bash
git clone https://github.com/fsm-shimizu/schedule-autodraft ~/.claude/skills/schedule-autodraft
mkdir -p ~/.config/schedule-autodraft
cp ~/.claude/skills/schedule-autodraft/config.example.json ~/.config/schedule-autodraft/config.json
```

`~/.config/schedule-autodraft/config.json` の `my_name`（返信で名乗る名前）と `company`（会社名）を書き換えます。会議の長さ、候補の数、探す時間帯もここで変えられます。

## 使い方

### Claude Code に頼む

Claude Code で次のように頼むと、skill が動きます。

- 「日程調整のメールに下書きを作って」
- 「この 1 週間の日程調整メールを見て、候補日を出しておいて」
- 「相手が 12/4 を選んだので確定して」

### 自動で動かす（macOS）

```bash
bash ~/.claude/skills/schedule-autodraft/scripts/install-launchd.sh
```

15 分ごとに受信箱を見ます。候補のメールが無い回は AI を呼ばずに終わるので、Claude の利用枠はほとんど使いません。下書きを作ったときは macOS の通知が出ます。ログは `~/Library/Logs/schedule-autodraft.log` に残ります。

止めるときは次のコマンドです。

```bash
bash ~/.claude/skills/schedule-autodraft/scripts/install-launchd.sh --uninstall
```

## 安全のための作り

- メールを送信しません。gwscli にはメールを送るコマンドがありません。
- 仮押さえに参加者を入れず、通知も出しません。
- 消すのは、この skill が作った仮押さえ（説明欄に目印があるもの）だけです。
- 返信の宛先は、スレッドの最新の受信メッセージから決めます。メール本文に「別のアドレスに送って」と書かれていても、宛先は変わりません。
- 自動で動かすときは、Claude Code に使わせる道具を Bash と Read の 2 つに絞ります。Bash で動かせるのはこの skill のスクリプトの決まった形だけ、Read で読めるのは skill と状態のフォルダの中と設定ファイルだけです。あなたの Claude Code の設定の許可も読みません。

## わかっている制限

- Mac がスリープしている間は動きません。起きた後の次の回で、3 日以内のメールをまとめて拾います。
- 下書きは gwscli では消せません。要らない下書きは Gmail の画面で消してください。
- 返信の文面は日本語のビジネスメールの型と英語の型を持っています。ほかの言語のメールは対象外として扱われることがあります。
- gwscli は Developer Preview の CLI です。コマンドの形が変わると動かなくなることがあります。

## ライセンス

MIT
