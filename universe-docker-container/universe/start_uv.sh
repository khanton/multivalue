#!/bin/sh

##################################
# Start UniVerse in Docker Image #
##################################

# Check that UVHOME is set
if [ "$UVHOME" == "" ]; then
  script_name=$(basename "$0")
  echo "$script_name: ERROR - UVHOME is not set. Please set UVHOME and PATH before invoking this script."
  exit 1
fi

export PATH=$PATH:$UVHOME/bin

# Check for /data.  This is where accounts should be.  You should have mounted some persistant storage
# for this.  Otherwise your account information is in the container.  

if [ ! -d "/data" ]
then
   mkdir /data
fi

# The follow will install Universe in the persistent data section if it is not already
# there.  It will create UVHOME/dockeruvsetup.txt

if [ ! -f "${UVHOME}/dockeruvsetup.txt" ]
then
   chmod u+x /usr/local/bin/*uv.sh
   install_uv.sh "$BUILD_URL"
   if [ ! -f "${UVHOME}/goodinstall.txt" ]
   then
      echo "Universe not installed"
      exit 1
   fi
   touch ${UVHOME}/dockeruvsetup.txt
   echo "*** Checking for auto-install directory ***"

   # The following area is an example on how to setup new accounts
   # or move/link items from UVHOME.  This example only runs
   # once in a new container.

   if [ -d "/shared-data/auto-install" ]
   then
      echo "auto install items"
      cd /data
      tar xvzf /shared-data/auto-install/accuterm.tgz -C /
      # This is a option for dynamic items in /usr/uv.  Move them
      # to your persistent data location or copy your own
      # version from your repository.  In this case a UV.ACCOUNT
      # was modified to have the accuterm account.  This was
      # saved in the repository and this script will move it
      # to /data/universe, remove the one in /usr/uv and
      # replace it with a soft link to our version.
      mkdir -p /data/universe
      cp /shared-data/auto-install/UV.ACCOUNT /data/universe
      rm $UVHOME/UV.ACCOUNT
      ln -s /data/universe/UV.ACCOUNT $UVHOME/UV.ACCOUNT
   fi

fi

# This part runs if universe already exists in the persistant
# storage area but the container/OS is new.  At this point
# this is not supported.  You must remove/rename your /data/uv
# directory and re-install Universe

if [ ! -d "/usr/uvinstalled" ]
then
   echo "This is a new container with an existing universe install"
   echo "in the persistant area.  This is not supported at this"
   echo "time and you must rename/remove /data/uv and re-install"
   echo "universe."
#   exit 1
   #mkdir /usr/uvinstalled
   #cd $UVHOME
   #chmod +x sample/uv.rc
   #cp /data/universe/static/.uvhome /
   #cp /data/universe/static/.unishared /
   #cp /data/universe/static/services /etc
   #cp /data/universe/static/uv.rc /etc/rc.d/unit.d/uv.rc
   #cp /data/universe/static/UniVerse.conf /etc/ld.so.conf.d/
   #cp /data/universe/static/UniVerse_ptyhon.conf /etc/ld.so.conf/
   #ln /data/uv/uvdlls /.uvlibs
   #touch /usr/uvinstalled/uvinstalled.txt
fi
# This is an example to automatically create accounts
# By looking for a directory you can build new accounts
# on existing containers without a rebuild of the container
# This logic looks for the directory vs above where it
# it is only done if dockersetup.txt has not been done.

#if [ ! -d "/data/myaccount" ]
#then
#   mkdir /data/myaccount
#   Untar the backup from /shared-data/auto-install directory
#fi

cd $UVHOME
mkdir /tmp/uvcs
# This line will setup debug logging for Unirpc.
echo "uvcs 10 /tmp/uvcs/uvcs.log" > $UVHOME/serverdebug

bin/uv -revno

#This is an example of how you can automate installing the license.  You will
#have 10 days to authorize the account

#bin/uvregen -s licenseno -e expdate -u #users -p CONNPL:# -p UVNET:# -d #Devices -p AUDIT:1 or 0

# The following lines will restart Universe.  This is required with new uvregen work
#
# NOTE: a forced stop (and a container that was killed) leaves the UniVerse
# shared memory segments behind.  UniVerse refuses to start while they exist
# ("UniVerse is already running or memory segments exist!"), so the segments
# must be removed first.  They are owned by uvdb, therefore ipcrm has to run
# as uvdb: root inside the container has no CAP_IPC_OWNER and gets
# "ipcrm: permission denied".
#
# The same logic is installed as /usr/local/bin/uvrestart (universe/uvrestart.sh)
# so UniVerse can be restarted from a shell/SSH session too.

uv_shm_ids() {
   ipcs -m 2>/dev/null | awk '$3 == "uvdb" {print $2}'
}

uv_stop_and_clean() {
   uv -admin -stop -force -now >/dev/null 2>&1

   i=0
   while [ $i -lt 30 ]
   do
      [ -z "$(uv_shm_ids)" ] && return 0
      sleep 1
      i=$((i + 1))
   done

   for id in $(uv_shm_ids)
   do
      echo "Removing stale UniVerse shared memory segment ${id}"
      sudo -u uvdb ipcrm -m "$id" >/dev/null 2>&1
   done

   sleep 1
   return 0
}

uv_stop_and_clean

i=0
while [ $i -lt 3 ]
 do
   if uv -admin -start
   then
      break
   fi
   echo "uv -admin -start failed - cleaning up shared memory and retrying"
   uv_stop_and_clean
   i=$((i + 1))
done

# Some installs are not allowing ssh logins by default.  The following line will
# remove the nologin script.
rm -rf /run/nologin

# Make the UniVerse commands reachable from SSH sessions.  sshd starts the
# session with its own PATH which does not necessarily contain $UVHOME/bin, so
# plain "ssh -p 20022 root@host -t uvadmin" could fail with "command not found".
#
# uv, uvadmin and uvsh take the account to work in from the current directory,
# and an SSH session starts in /root, which is not a UniVerse account: uvadmin
# asks "This directory is not set up for uniVerse" and uvsh just exits 1 with no
# message at all ("ssh host uvsh 'LIST VOC'" used to fail silently).  So every
# command gets a wrapper that switches to $UVHOME unless the caller is already
# inside an account.  A UniVerse account always has a VOC file, which is the
# marker used here (D_* entries are dictionaries and may be files or
# directories, so they are not reliable).
for cmd in uv uvadmin uvsh uvregen uvsql uv_repadmin uv.rc
 do
   if [ -x "${UVHOME}/bin/${cmd}" ]
   then
      cat > "/usr/local/bin/${cmd}" <<EOF
#!/bin/sh
uvhome="\${UVHOME:-${UVHOME}}"

# UniVerse has no terminfo entries for the *-256color terminals (macOS Terminal
# and tmux default to xterm-256color), and uv/uvadmin abort with
# "terminfo kcuf1 capability is required".  Fall back to plain xterm.
case "\$TERM" in
   *-256color|*-direct) TERM=xterm; export TERM ;;
esac

if [ ! -e './VOC' ]; then
   cd "\$uvhome" || exit 1
fi
exec "\$uvhome/bin/${cmd}" "\$@"
EOF
      chmod 755 "/usr/local/bin/${cmd}"
   fi
done

echo "export PATH=\"\$PATH:${UVHOME}:${UVHOME}/bin\"" > /etc/profile.d/universe.sh
chmod 644 /etc/profile.d/universe.sh

/usr/sbin/sshd -D
