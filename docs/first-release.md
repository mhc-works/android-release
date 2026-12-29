# The first release of an app

Do this once for each app, in this order. Afterwards a release needs no hand. Google renames its menus now and then: search the Play Console for the key word of the step.

Each app has its own upload key and its own service account. Never paste a key, a password or a JSON file into an issue, a pull request or a chat. The commands below read them from files. Keep these files outside every repository.

## 1. Create the upload key

The upload key proves to Google Play that a bundle comes from you. Google can replace it if you lose it.

```bash
keytool -genkeypair -v -keystore <folder>/upload.jks -alias upload -keyalg RSA -keysize 2048 -validity 10000
keytool -list -v -keystore <folder>/upload.jks | grep 'SHA256:'
```

`keytool` asks for the password. Do not type it on the command line. Its default format, PKCS12, uses one password for the keystore and the key. The second command shows the public fingerprint for the input `upload_key_sha256`.

Back up the file and its password off this computer.

## 2. Store the upload key as secrets

The secrets belong in the environment `release`, which admits only the branch `main`. Run this in a clone of the app. You can safely repeat both commands.

```bash
gh api -X PUT 'repos/{owner}/{repo}/environments/release' \
  -F 'deployment_branch_policy[protected_branches]=false' -F 'deployment_branch_policy[custom_branch_policies]=true'
gh api -X POST 'repos/{owner}/{repo}/environments/release/deployment-branch-policies' -f name=main -f type=branch
```

This must show `branch main` and nothing else:

```bash
gh api 'repos/{owner}/{repo}/environments/release/deployment-branch-policies' --jq '.branch_policies[] | "\(.type) \(.name)"'
```

Now store the key. Use the secret names that the repository already has.

```bash
base64 -w0 <folder>/upload.jks | gh secret set ANDROID_KEYSTORE_BASE64 --env release
gh secret set ANDROID_KEYSTORE_PASSWORD --env release   # asks for the password
```

The environment protects nothing if anybody can push to `main`. A ruleset of the repository must allow changes to `main` only through a pull request.

If the same names exist as secrets of the repository, delete all of them, also the service account, after the first release that succeeds. Any workflow on any branch can read them. They also hide a missing secret of the environment, because GitHub then uses the one of the repository. `gh secret list` must not show the names any more. The next release proves that the environment has its own.

Do not store the service account yet. Google Play accepts an upload by a service account only after the first upload by hand.

## 3. Build the first bundle

1. Add the call of the workflow to the app, as the [README](../README.md#use-it-in-an-app) shows.
2. Create the label `release` in the repository.
3. Set the label on the pull request and merge it.
4. Download the bundle from the run. Take the ID of that run, never the newest artifact with this name:

   ```bash
   gh run download <run ID> -n signed-release-bundle
   ```

The run also sets the tag. The version code of this bundle is therefore used up, and the next release takes a higher one.

## 4. Create the app in the Play Console

1. Open the [Play Console](https://play.google.com/console) and choose **Create app**.
2. Choose the default language. It must be the language of the input `release_notes_language`, or add that language to the store listing. Google Play takes release notes only for a language of the listing.
3. Accept the declarations and create the app.

Google Play takes the package name from the first bundle. Nobody can change it afterwards.

## 5. Choose the app signing key

- **New app:** let Google generate the app signing key. Your key stays the upload key.
- **App that is already installed with your own key:** transfer that key to Google Play before the first upload. The page **Play app signing** gives you the tool and the command. Otherwise nobody can update the installed app. Then register the certificate of the upload key on the same page:

  ```bash
  keytool -exportcert -rfc -keystore <folder>/upload.jks -alias upload -file <folder>/upload-certificate.pem
  ```

An app signing key never goes to GitHub.

If the app uses passkeys or app links, copy every SHA-256 fingerprint of the app signing key from **Play app signing** to the server of the app. Google signs the installed app with that key.

## 6. Upload the first bundle

1. Open **Testing > Internal testing** and create an email list with the Google accounts of the testers.
2. Create a release, upload `app-release.aab` and roll it out.
3. Fill in what the Play Console still asks for, for example the store listing, the content rating and the data safety form.
4. Open the opt-in link on each device with the account of a tester and install the app.

## 7. Create the service account

1. In the [Google Cloud Console](https://console.cloud.google.com), enable the **Google Play Android Developer API**.
2. Create a service account for this app without any role. Create a JSON key for it and save the file outside every repository.
3. In the Play Console, open **Users and permissions** and invite the email address of the service account. Under the app permissions, add only this app with the right to release to testing tracks.
4. Store the key and delete the file:

   ```bash
   gh secret set PLAY_SERVICE_ACCOUNT_JSON --env release < <folder>/play-service-account.json && rm <folder>/play-service-account.json
   ```

## 8. Check the result

Merge the next pull request with the label `release`. The new version appears under **Internal testing**, and the testers get it as an update.
