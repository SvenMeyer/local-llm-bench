if [ -e /dev/dri/intel-igpu ]; then
  export KWIN_DRM_DEVICES=/dev/dri/intel-igpu
elif [ -e /dev/dri/by-path/pci-0000:00:02.0-card ]; then
  export KWIN_DRM_DEVICES="$(readlink -f /dev/dri/by-path/pci-0000:00:02.0-card)"
fi
export DRI_PRIME=0
export __NV_PRIME_RENDER_OFFLOAD=0
export VK_LOADER_DRIVERS_DISABLE="*nvidia*"
