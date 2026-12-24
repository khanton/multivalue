#!/bin/sh

###########################################################################
# Restart UniVerse inside the running container.                          #
#                                                                         #
# "uv -admin -stop -force" leaves the UniVerse shared memory segments      #
# behind, and "uv -admin -start" refuses to start while they exist         #
# ("UniVerse is already running or memory segments exist!").  The segments #
# are owned by uvdb, and root inside the container has no CAP_IPC_OWNER,   #
# so ipcrm must run as uvdb.  start_uv.sh does the same dance at container #
# start; this script makes the same restart possible from a shell/SSH      #
# session without recycling the whole container.                          #
###########################################################################

UVHOME="${UVHOME:-/usr/uv}"
export PATH="$PATH:$UVHOME/bin"
cd "$UVHOME" || exit 1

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
      exit 0
   fi
   echo "uv -admin -start failed - cleaning up shared memory and retrying"
   uv_stop_and_clean
   i=$((i + 1))
done

echo "Unable to start UniVerse" >&2
exit 1
